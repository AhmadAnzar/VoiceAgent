# 7. A caller is identified by a phone number they say, and nothing more

Status: accepted, known weakness

## Context
Anyone can phone the clinic's line, and callers do not log in. The bot still needs to find a
caller's bookings to move or cancel them, and it is nicer if it notices that a caller already has one.

## Decision
- The bot greets everyone identically and never says a name or booking detail first.
- Once the caller says a phone number, the bot looks up that number's upcoming bookings
  (`list_my_appointments`) and mentions only the doctor and time, never a name.
- Cancelling and moving need the same number the booking was made with (enforced in SQL).
- Past visits are not looked up: there is no patient history table, only upcoming bookings.

## Consequences
- A phone number is a weak secret. Someone who knows a patient's number can learn that patient's
  next doctor and time, and can cancel the booking. That already held for cancelling; this decision
  limits what is spoken (no names) but does not remove it.
- Stronger options if a clinic needs them: a one-time code sent to that number by SMS or Telegram
  before anything is revealed or changed; or reading nothing back and sending details to the number.
- The behaviour is a prompt rule, checked by the eval scenario `asks_for_number_before_discussing_a_patient`.
  The rule that matters most (cancel needs the matching number) is in the database, not the prompt.
