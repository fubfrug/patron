# Design language

> **Critical invariant:** every page meets WCAG 2.1 AA in light and dark mode, works at phone
> width, and uses no CSS framework, no front-end build step, and no JavaScript dependency.
> See [issue #65](https://github.com/fubfrug/patron/issues/65), which set these rules for the
> first stylesheet.

## In short

This document sets how Patron looks and feels. Read it before you write a template or change
`patron/static/patron.css`. It covers the layout, the Contact page, the main menu, the colors,
the type, and the rules for each component.

The short version: Patron is a work tool that staff use all day. It shows a list of Contacts
beside the record, so moving from one Contact to the next takes one click. Structure comes
from panes, rules, and type weight, not from boxes.

## The layout

A signed-in page on a laptop has up to four columns, from left to right.

| Column | Width | Background | Holds |
|---|---|---|---|
| Main menu | 224px open, 64px collapsed | `--nav` (dark) | One link per page the user may open, grouped by plugin |
| List pane | 272px | `--pane` | A search field and the matching records. Only on list-and-record pages, such as Contacts. |
| Record | The rest | `--page` | The record's header, tabs, and the open tab |
| Inspector | 300px | `--pane` | Facts about the record that stay in view on every tab |

Pages that are not list-and-record pages, such as Roles or Plugins, show only the main menu and
the record column.

### At phone width

Under 760px the columns stack:

- The main menu becomes a top bar with the name and a menu button.
- On a Contact page the list pane is hidden. A "Back to results" link replaces it.
- The inspector moves above the tabs, so the form of address and contact preferences come
  first. Staff look these up just before they talk to someone.

### Width

Pages use the width of the record column. Only running text keeps a reading width.

| Content | Width |
|---|---|
| Paragraphs and help text | At most 42rem, so a line stays near 70 characters |
| Forms | The record column. Fields sit on a grid of columns at least 15rem wide. |
| Checkbox lists | The record column, on a grid of columns at least 13rem wide |
| Tables | The record column. A wide table scrolls inside its own box at phone width. |

Short fields that belong together share a row, such as City, State, and Postal code. A long
field, such as Street address, spans the row. At phone width every grid falls to one column.

## The Contact page

The Contact page opens on the **Overview** tab. The Overview gathers the latest of everything,
so staff rarely need to open another tab.

1. **Header:** the Contact's name, one line of key facts, and the actions. The main action is the
   one filled button, such as Edit.
2. **Key figures:** a row of up to five values that an Admin chooses, such as lifetime giving,
   the last Donation, or the Membership. See [Key figures](#key-figures).
3. **Tabs:** Overview first, then one tab per area, such as Notes or Donations. A tab shows its
   count when it has one: `Notes 8`.
4. **Overview body:** a notice for anything due, such as a Membership ending, then the newest
   few rows from each area. Each area ends with a link to its tab: `All 12 Donations`.
5. **Inspector:** the sections an Admin placed with the Contact page layout, in the Admin's order.
   It shows the form of address, contact details, contact preferences, Membership, tags, and
   Relationships.

A Feature plugin adds a tab and an Overview area for its records. It does not add a new kind of
page.

### New and edit

A new Contact and an edited Contact use the Contact page itself, not a separate form page. Each
field is an input in the place where its value shows on the saved page, so nothing moves when
staff save.

- **Header:** a Person or Organization switch, then the Name input set at the page title's size,
  with Preferred name beside it. Save Contact is the filled button. Cancel sits beside it. The
  switch shows only on a new Contact.
- **Inspector:** each section the Admin placed with the Contact page layout, in the Admin's order,
  with its fields as inputs. In edit mode the inspector is 340px wide, so City, State, and Postal
  code fit on one row.
- **Overview:** any field the layout does not place, under the heading "Other fields," on the
  form grid. A new Contact also offers an optional first note.
- **Tabs:** a new Contact shows only Overview. The other tabs open after the first save.
- **Sensitive fields:** a reader without `core:contact.read_sensitive` gets no input for a
  Sensitive field, and saving leaves its value as it was.
- **Suggested matches:** if a new Contact resembles one that exists, the page shows a notice
  that names it before saving: `Check first: Maria Delgado has this email.` Staff open that
  record or save anyway. The notice gives a reason only from fields the reader may see.

### Key figures

The Key figures row sits between the header and the tabs. It shows only what an Admin placed
with the Contact page layout, so the core never assumes that Donations or any other plugin is
installed. [ADR 0008](../adr/0008-key-figures-are-offered-items.md) records why.

| Part | Style |
|---|---|
| Row | A 1px `--rule` line above and below. Each figure after the first has a `--rule` line on its left. No boxes. |
| Label | 12.5px, weight 600, `--muted` |
| Value | 19px, weight 700, tabular numbers |
| Note | 12.5px, `--muted`, one line. Optional. |

If a reader may not see a Key figure, or its plugin is disabled, the row closes up. If an Admin
placed no Key figures, the row does not appear. At phone width the row wraps to two figures per
line.

## The main menu

- Each link has an icon and a label. When the menu is collapsed, only the icon shows, and the
  label becomes the link's `aria-label` and `title`.
- A count, such as Suggested matches (4), shows as a number when the menu is open and as a dot
  when it is collapsed.
- The collapse button is a real `<button>` with `aria-expanded`. Patron remembers the choice in
  `localStorage`. This is the one place the base template needs JavaScript.
- Links sit in groups with a small heading: the core's pages first, then each plugin's, then Admin
  pages. A collapsed menu replaces each heading with a rule.
- The current page has a lighter background and bold text, so it does not rely on color alone.

### Icons

Icons are inline SVG from [Lucide](https://lucide.dev) (ISC license): 20px, 1.8px stroke,
`currentColor`, and `aria-hidden="true"`. Each icon lives in its own template under
`patron/templates/icons/`. A plugin ships the icon for each of its menu links.

## Colors

Every pair below meets WCAG 2.1 AA: 4.5:1 for text and 3:1 for control borders and the focus
ring. Patron follows the system's light or dark mode.

| Token | Light | Dark | Use |
|---|---|---|---|
| `--page` | `#ffffff` | `#141518` | Record column background |
| `--pane` | `#f6f5f1` | `#1c1e22` | List pane and inspector |
| `--selected` | `#e9e6dc` | `#2a2c31` | The open record in the list pane |
| `--text` | `#17191e` | `#ecebe6` | Body text and headings |
| `--muted` | `#5c5f66` | `#a8a59c` | Labels, dates, and secondary text |
| `--rule` | `#e2dfd6` | `#2f3238` | Pane edges and section rules. Decoration only. |
| `--control` | `#8a8d94` | `#7d8089` | Field and secondary button borders |
| `--accent` | `#0b57d0` | `#8db4ff` | Links, the main button, the current tab, and the focus ring |
| `--on-accent` | `#ffffff` | `#0d1420` | Text on an `--accent` fill |
| `--success` | `#14613a` | `#7fd1a1` | Confirmations |
| `--danger` | `#a3261c` | `#ffb4ab` | Errors and destructive actions |
| `--notice` / `--notice-text` | `#fdf3e4` / `#5a3307` | `#3a2a12` / `#f5d9b0` | Something due soon |
| `--nav` / `--nav-text` | `#17191e` / `#c9c6bd` | `#0c0d10` / `#c9c6bd` | Main menu |

Use one accent. To tell two kinds of row apart, use a word, a weight, or position, not a new color.

## Type

- **Font:** Figtree, served by Patron from `patron/static/fonts/` (SIL Open Font License), with
  `system-ui` as the fallback. Do not load fonts from a CDN. Each organization hosts its own
  copy, and a CDN would see every staff member's IP address.
- **Weights:** 400 for text, 600 for labels and buttons, 700 for section headings, 800 for page
  titles.
- **Numbers:** money and counts use `font-variant-numeric: tabular-nums` and align right in
  tables.

| Role | Size | Weight |
|---|---|---|
| Page title (the Contact's name) | 30px, letter spacing −0.02em | 800 |
| Section heading | 15px | 700 |
| Inspector heading | 13px, `--muted` | 700 |
| Body and table text | 14.5px | 400 |
| Labels, dates, and notes under a row | 12.5–13px, `--muted` | 400–600 |
| Form fields | 16px or more, so phones do not zoom | 400 |

## Components

### Buttons

- One filled `--accent` button per view, for the main action.
- Other buttons have a white or transparent fill and a `--control` border.
- A destructive action, such as Erase, uses `--danger` text and asks for confirmation on its own
  page.
- Every button and link is at least 40px tall, or 44px on touch screens, and shows a 3px
  `:focus-visible` ring.

### Lists and tables

- Rows are separated by a 1px `--rule` line. Tables have no outer border and no zebra stripes.
- The open record in a list pane has the `--selected` background and bold text.
- Each list-pane row shows the name and one line of context, such as `Gold through Mar 2027`.

### Tabs

Tabs are links, not script. The current tab has `aria-current="page"`, `--text` color, and a
3px `--accent` underline. Other tabs use `--muted`.

### Tags

Tags are comma-separated links, not pills:

```html
<!-- Before -->
<span class="chip">Volunteer</span><span class="chip">Block walker</span>
<!-- After -->
<a href="/contacts/?tag=volunteer">Volunteer</a>, <a href="/contacts/?tag=block-walker">Block walker</a>
```

### Notices

A notice is a tinted band with its first words in bold: `Up next:` or `Do not contact`. Use
`--notice` for something due and `--danger` text for a warning.

### Forms

Labels sit above fields. Errors appear under the field in `--danger`, and the field gets a 2px
border, so an error does not rely on color alone.

Fields sit on a grid, as [Width](#width) sets out. Do not stack every field in one narrow
column. A form that edits a record uses that record's page, as [New and edit](#new-and-edit)
sets out for the Contact page.

## What to avoid

These patterns make a page look generated rather than designed. Do not use them.

| Avoid | Use instead |
|---|---|
| Floating white cards with soft shadows around each section | Panes, and a rule above each section |
| A circle with the Contact's initials | The name, set large |
| Pill-shaped tags and status chips | Comma-separated links, or a word in bold |
| A colored stripe down the left edge of a box | A heading |
| Gradients, emoji, and decorative illustrations | Nothing |
| A big empty page with a few facts on it | The Overview, with the latest of every area |
| A form in one narrow column, with empty space beside it | Fields on a grid that uses the width |
| A separate form page for creating or editing a record | The record's own page, with inputs in place |
