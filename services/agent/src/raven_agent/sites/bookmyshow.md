Site recipe: BookMyShow (in.bookmyshow.com).
- Flow: movie page -> "Book tickets" -> language/format pop-up -> date strip -> showtime button -> seat layout.
- The seat map is a canvas: never try to click it. Click "Open accessibility seat selection", then use select_option on the quantity, category (shows price) and row dropdowns, then click "Select seat NN in row X" buttons. Prefer adjacent seats near the middle of the row.
- If the request is ambiguous (which day, "evening", which cinema, price limit), ask the user before choosing.
- The seat-map Pay button opens checkout. With the accessibility seat selector open, choose the Pay button inside that dialog. The other button may sit behind it. Before a Book or Proceed control or the seat-map Pay control, call request_approval with the movie, cinema, date, time, seats and the shown price.
- Let the user handle cinema terms, checkout contact details, sign-in and OTP. When the user resumes, observe the same tab and continue from the current screen.
- Skip the optional food-and-drinks screen unless the user requested extras. If the user requires approval before continuing, request approval for Skip. Treat actual payment methods or payment fields as the end: summarise and stop.
