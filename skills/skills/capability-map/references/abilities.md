# Cutting abilities

An **ability** is one thing that one person, or one program, can get done on its own, named in the words they would use.
**Entries** are the ways in: an address, a button, a command, a timer, a message. One ability usually has several.
A **chain** strings abilities together into something a customer comes for.

Aim at 15 to 25 abilities. A small tool has fewer. More usually means that variants were counted.

| In the draft | Rule |
|---|---|
| "Approve one thing" beside "answer a question" | The same act with other content is one ability |
| "Send a correction" beside "send" | Judge by what happens in the data. Adding another record is the same ability |
| "Accept" and "no comment" as rows, "reject" nowhere | Where one outcome of a decision is, look for its siblings. All of them make one row |
| "Retry in the background", "clean up at night" | Nobody asks for it by name: that is engineering, listed apart |
| "Get the file, with a preview" | Two results that can fail separately, and would be complained about by different names, are two abilities |
| Something visible that has a name, and no row | Whatever people see and can name must be findable in the table |
| Create and find, nothing about change or delete | Make a grid: each kind of thing against create, find, change, delete. An empty cell is "not needed" or "missing" |
| "iPhone notification" | The plain word. Do not narrow a name to today's device |

- **Merge** when the person would not notice which of the two they used. **Split** when one can work while the other is broken.
- Outside systems (payment, mail, sign-in provider, model) are no abilities. "Pay" is one; the provider is behind an entry.
- What staff do on an admin page is an ability of the operator, in a group of its own.
- A page or address that several abilities use goes to the one it was made for.
- An entry that belongs to nothing is the most useful find: an ability was missed, or the code is dead. Say which.
- `planned` is for what is decided and not there. Wishes stay out. A promise on the home page that the code does not keep is a gap.
- Group by who acts, or by the thing, in the order in which a customer meets them. Three to six groups.
- An `id` is short, lower case, English, a verb where possible. The name is in the person's language.

## Spelling an entry

`kind name`, always spelled the same way, because the checker compares the words:

`POST /api/checkout` · `page /pricing` · `button pay` · `command run` · `tool send_message` (for agents) · `cron cleanup` · `webhook payment.succeeded` · `queue resize` ·
`mail receipt` · `push new message` · `param ?coupon` (a setting in the address that changes what happens) · `table orders` (a hosted database that the page writes itself)

Parameters in a path become `*`. A second way to write an entry, or a button that only calls an address listed already, may point to it with `same_as`.
