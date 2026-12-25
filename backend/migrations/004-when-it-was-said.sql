-- When the unfinished words were said: [[start, end, letters], ...] in seconds, the pieces of `tail` in their order.
-- No words stand here, so nothing is left of a recording that was thrown away. A program from before this step writes only `tail`: then the letters do not add up, and nobody believes the times.
alter table recording add column if not exists tail_at jsonb not null default '[]';
