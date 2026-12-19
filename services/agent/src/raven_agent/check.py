"""Model provider connectivity check.

    uv run python -m raven_agent.check                         # provider from RAVEN_PROVIDER (default experiential)
    uv run python -m raven_agent.check --provider gemini

Shows whether a key is configured (never the key itself), what the key can reach, then sends one tiny prompt to
each configured model (primary, then fallbacks) separately, with no retry or fallback, and prints the outcome,
latency and who served it. Costs a few tokens per model.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
import time

from .config import Settings, load_experiential_api_key, load_gemini_api_key

PROMPT = "Reply with the single word: ok"
TIMEOUT_S = 60.0


# ---- Gemini ---------------------------------------------------------------------------------------

async def _gemini(settings: Settings) -> int:
    key = load_gemini_api_key()
    if not key:
        print("No Gemini key: set GEMINI_API_KEY in this window or run scripts/set-gemini-key.ps1.")
        return 2
    print(f"Key: found ({'GEMINI_API_KEY env var' if os.environ.get('GEMINI_API_KEY') else 'Credential Manager'}, {len(key)} chars)")
    from google import genai
    from google.genai import errors

    from .providers.gemini import _map_api_error, _map_response

    client = genai.Client(api_key=key)
    print("\nModels this key can call (generateContent):")
    names: list[str] = []
    try:
        async for m in await client.aio.models.list():
            name = (m.name or "").removeprefix("models/")
            if "generateContent" in (getattr(m, "supported_actions", None) or []) and name.startswith(("gemini", "gemma")):
                names.append(name)
        print("  " + ("\n  ".join(sorted(names)) if names else "(none listed)"))
    except Exception as exc:
        print(f"  could not list models: {type(exc).__name__}: {str(exc)[:160]}")

    async def probe(model: str) -> str:
        started = time.monotonic()
        try:
            resp = await asyncio.wait_for(client.aio.models.generate_content(model=model, contents=PROMPT), timeout=TIMEOUT_S)
            text = _map_response(resp, model).text.strip().replace("\n", " ")[:40]
            return f"OK      {time.monotonic() - started:5.1f} s  reply={text!r}"
        except TimeoutError:
            return f"HANG    no reply within {TIMEOUT_S:g} s"
        except errors.APIError as exc:
            err = _map_api_error(exc)
            return f"FAIL    {time.monotonic() - started:5.1f} s  {err.code}: HTTP {exc.code} {exc.status or ''} {(exc.message or '')[:120]}"
        except Exception as exc:
            return f"FAIL    {time.monotonic() - started:5.1f} s  network: {type(exc).__name__}: {str(exc)[:120]}"

    return await _probe_all([settings.gemini_model, *settings.gemini_fallback_models], names, probe)


# ---- Experiential ---------------------------------------------------------------------------------

async def _experiential(settings: Settings) -> int:
    import httpx

    from .providers.base import Message, ProviderRequest
    from .providers.experiential import ExperientialProvider, map_error, map_response

    key = load_experiential_api_key()
    if not key:
        print("No Experiential key: set EXPERIENTIAL_API_KEY in this window or run scripts/set-experiential-key.ps1.")
        return 2
    print(f"Key: found ({'EXPERIENTIAL_API_KEY env var' if os.environ.get('EXPERIENTIAL_API_KEY') else 'Credential Manager'}, "
          f"{len(key)} chars, {'xpl_ prefix' if key.startswith('xpl_') else 'unexpected prefix'})")
    base = settings.experiential_base_url.rstrip("/")
    root = base.removesuffix("/v1")
    headers = {"Authorization": f"Bearer {key}"}
    names: list[str] = []
    async with httpx.AsyncClient(timeout=30) as client:
        try:
            r = await client.get(f"{root}/api/v1/credits", headers=headers)
            if r.status_code == 200:
                d = r.json().get("data") or {}
                total, used = d.get("total_credits"), d.get("total_usage")
                if isinstance(total, (int, float)) and isinstance(used, (int, float)):
                    print(f"Credits: {total - used:.4f} USD left ({used:.4f} of {total:.4f} used)")
                else:
                    print(f"Credits: {d}")
            else:
                print(f"Credits: could not read (HTTP {r.status_code} {map_error(r).message})")
        except Exception as exc:
            print(f"Credits: could not read ({type(exc).__name__})")

        try:
            r = await client.get(f"{base}/models", headers=headers)
            if r.status_code == 200:
                names = [m.get("id", "") for m in r.json().get("data", [])]
                ds = sorted(n for n in names if "deepseek" in n.lower())
                print(f"\nModels this key can call: {len(names)}. DeepSeek ones:")
                print("  " + ("\n  ".join(ds) if ds else "(none)"))
            else:
                print(f"\nCould not list models: HTTP {r.status_code} {map_error(r).message}")
        except Exception as exc:
            print(f"\nCould not list models: {type(exc).__name__}: {str(exc)[:160]}")

        builder = ExperientialProvider(model="probe", api_key=key, base_url=base, client=client)
        req = ProviderRequest(system="", messages=[Message("user", PROMPT)], max_output_tokens=256)

        async def probe(model: str) -> str:
            started = time.monotonic()
            try:
                body = builder.build_body(req, model)
                body["gateway"] = {"retry": {"max_attempts_per_route": 1, "max_total_attempts": 1}}
                r = await client.post(f"{base}/chat/completions", headers=headers, json=body, timeout=TIMEOUT_S)
                took = time.monotonic() - started
                if r.status_code >= 400:
                    err = map_error(r)
                    return f"FAIL    {took:5.1f} s  {err.code}: {err.message}"
                data = r.json()
                res = map_response(data, model)
                cost = (data.get("usage") or {}).get("cost")
                return (f"OK      {took:5.1f} s  reply={res.text.strip()[:40]!r}  served_by={data.get('provider')}"
                        f"  tokens={res.input_tokens}/{res.output_tokens}{f'  cost=${cost:.6f}' if isinstance(cost, (int, float)) else ''}")
            except httpx.TimeoutException:
                return f"HANG    no reply within {TIMEOUT_S:g} s"
            except Exception as exc:
                return f"FAIL    {time.monotonic() - started:5.1f} s  {type(exc).__name__}: {str(exc)[:120]}"

        return await _probe_all([settings.experiential_model, *settings.experiential_fallback_models], names, probe)


async def _probe_all(models: list[str | None], names: list[str], probe) -> int:
    configured = [m for m in models if m]
    if not configured:
        print("\nNo model configured; nothing to probe.")
        return 2
    print(f"\nProbing configured models ('{PROMPT}', {TIMEOUT_S:g} s limit each, no retries):")
    ok = []
    for model in configured:
        note = "" if not names or model in names else "   (not in the list above)"
        line = await probe(model)
        ok.append(line.startswith("OK"))
        print(f"  {model:32s} {line}{note}")
    return 0 if any(ok) else 1


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--provider", choices=["experiential", "gemini"], default=None)
    args = parser.parse_args()
    settings = Settings.from_env()
    provider = args.provider or (settings.provider if settings.provider in ("experiential", "gemini") else "experiential")
    print(f"Provider: {provider}")
    return await (_gemini(settings) if provider == "gemini" else _experiential(settings))


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
