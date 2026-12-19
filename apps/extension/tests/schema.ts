import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import Ajv2020 from "ajv/dist/2020.js";
import addFormats from "ajv-formats";
import { SCHEMAS } from "./harness.ts";

const ajv = new Ajv2020({ allErrors: true, strict: false });
(addFormats as unknown as (a: Ajv2020) => void)(ajv);
for (const f of readdirSync(SCHEMAS)) ajv.addSchema(JSON.parse(readFileSync(join(SCHEMAS, f), "utf8")));

/** Throws with the schema errors if `value` does not match the named contract. */
export function assertSchema(name: "page-observation" | "action-result", value: unknown): void {
  const validate = ajv.getSchema(`https://raven.local/schemas/${name}.schema.json`)!;
  if (!validate(value)) {
    throw new Error(`${name} schema violation: ${ajv.errorsText(validate.errors, { separator: "\n" })}`);
  }
}
