-- The name of the folder a session works in, so that the person reads that and no number, when it has no name of its own. The last part only, never the path; the first one it told stays.
alter table session add column if not exists folder text check (char_length(folder) between 1 and 60);
