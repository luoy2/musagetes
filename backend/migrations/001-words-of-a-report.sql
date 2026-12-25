-- What a report says, without its tags: the search under what is done looks here. Null: not read yet; the first search reads it from the file.
alter table todo add column if not exists words text;
grant update (words) on todo to musagetes_app;
