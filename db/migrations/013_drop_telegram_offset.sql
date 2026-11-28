-- The Telegram poller keeps its own position in a file (logs/telegram_offset.txt), so the table and
-- functions added for it in 012 are not used.
DROP FUNCTION save_telegram_offset(bigint);
DROP FUNCTION telegram_next_offset();
DROP TABLE telegram_poll;
