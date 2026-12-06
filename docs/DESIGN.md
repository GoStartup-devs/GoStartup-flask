# GoStartup UI Design Spec

The look is inspired by AUI's campus mobile app: a solid color band at the top of every
page, big bold white titles, rounded white cards with soft shadows, circular icon buttons,
and a bottom tab bar on phones. GoStartup uses its own brand color, **#6b26ff**, wherever
that app uses green, plus its own logo and names. Do not copy any other app's name,
logo, or university/club logos.

This spec is **binding for FE-1 and FE-2**. It changes only the look. Every template keeps
using exactly the context variables, endpoints and form fields from `docs/CONTRACT.md`.

---

## 1. Tokens (FE-1 defines them in `style.css` `:root`; FE-2 only references them)

| Token | Value | Use |
|---|---|---|
| `--color-primary` | `#6b26ff` | band, primary buttons, active tab/chip, links, icons |
| `--color-primary-600` | `#5a14f0` | hover / pressed |
| `--color-primary-700` | `#4a0fd0` | small text links on white (AA contrast) |
| `--color-primary-50` | `#f3edff` | tinted backgrounds, icon circles, "+" squircle |
| `--color-primary-100` | `#e6dbff` | outlines of outlined pills |
| `--color-ink` | `#14151a` | headings, dark pill buttons ("Refill"-style) |
| `--color-text` | `#2b2d33` | body text |
| `--color-muted` | `#7a7f8a` | subtitles ("3 upcoming events" style) |
| `--color-surface` | `#ffffff` | cards |
| `--color-canvas` | `#f6f6f9` | page background below the band |
| `--color-chip` | `#eef0f3` | grey pills, search field, segmented track, icon circles |
| `--color-danger` | `#e5383b` | count badge "9+", log out, rejected |
| `--color-success` | `#22a55b` | accepted / met / open-dot ONLY (never as brand) |
| `--color-warning` | `#f59e0b` | pending |
| accent gradients | orange `#ff7a45→#ff9a5c`, blue `#2f6fe4→#1f57c8`, pink `#e91e63→#c2185b`, brand `#8b55ff→#6b26ff→#5a14f0`, slate `#9aa1ad→#6f7785` | action tiles, category tiles, colored icon circles |
| `--radius-sm/md/lg/xl/pill` | `10px / 16px / 24px / 32px / 999px` | |
| `--shadow-card` | `0 6px 18px rgba(20,21,26,.08)` | cards, circles |
| `--shadow-float` | `0 14px 34px rgba(20,21,26,.14)` | hero card, modal |

Font: `Roboto, "Segoe UI", system-ui, -apple-system, "Helvetica Neue", Arial, sans-serif`.
Headings are weight 800, tight letter-spacing. Subtitles are 400 in `--color-muted`.
Big numbers use 800 with a smaller 700 unit (for example **88** *students*).

## 2. App shell (FE-1: `base.html` + `style.css`)

### 2.1 Color band header (on every page)
```
<header class="app-band {% block band_class %}{% endblock %}">
  <div class="app-band__bar container">
    <a class="band-brand" href="...">[logo mark svg]</a>
    <h1 class="band-title">{% block band_title %}{{ self.title() }}{% endblock %}</h1>
    <div class="band-actions">  icon buttons (white, 24px outline icons):
       bell -> notifications.list, with <span id="nav-unread-badge" class="badge-count">9+</span>
       (students only; show "9+" when > 9; hidden when 0),
       second icon: applications.mine (students) / students.directory (faculty),
       grid "menu" icon -> opens the nav drawer (all nav links + sign out)
    </div>
  </div>
  <div class="app-band__hero container">{% block band_hero %}{% endblock %}</div>
</header>
<main class="app-main container">{% block content %}{% endblock %}</main>
<nav class="tabbar">...</nav>
```
- The band is solid `--color-primary` with white text. The title is about 34px/800 on desktop and 28px on phones.
- New blocks: `band_class`, `band_title`, `band_hero`. The existing blocks `title`, `head`, `content`, `scripts` stay.
- Modifiers:
  - `app-band--curved`: convex arc bottom edge (Profile and Projects pages).
  - `app-band--tall`: extra bottom padding so the first card can overlap.
  - default: flat bottom edge (detail and form pages).
- `.overlap`: put this on the first element of `content` to pull it up over the band (`margin-top: -72px; position: relative; z-index: 1`). Use it with `app-band--tall`.
- Desktop (>= 900px): the nav links also sit in the band as white pills. The active link is a white pill with primary text.
- Phones (< 900px): the nav links are hidden, and the menu icon opens a slide-down drawer.
- Visitors see "Sign in" (white pill) and "Create account" (outlined white pill) instead of the icons.

### 2.2 Bottom tab bar (phones only, < 900px)
- White bar fixed to the bottom with a hairline top border, 4 equal slots of 26px outline icons, and a tiny label under each icon.
- Active slot: `--color-primary` (filled icon look). Inactive: `--color-ink` outline.
- Student slots: Home (`main.dashboard`), Projects (`projects.list`), Applications (`applications.mine`), Profile (`students.profile`).
- Faculty slots: Home, Students, Projects, Skills.
- Visitor slots: Home (`main.index`), Projects, Skills, Sign in.
- Add `padding-bottom` to `body` so content never hides behind the bar.

### 2.3 Modal (`app.js` + `style.css`)
- Replace `window.confirm` for the contract's confirm data attribute with a custom modal: dim backdrop, white sheet with `--radius-xl` radius, bold title, muted description, a full-width primary pill button, and a text "Cancel" button in the primary color.
- Esc and a backdrop click cancel the modal. Focus is trapped inside while it is open. Without JS, forms still submit (progressive enhancement).

## 3. Shared components (FE-1 implements in `style.css`; both FE agents use them)

| Class | Pattern |
|---|---|
| `.greeting`, `.greeting__hello`, `.greeting__name`, `.greeting__meta` | Inside the band: light "Good evening," (28px/300), big name (44px/800), bold meta line (for example "Student #168"). Morning, afternoon or evening comes from the server hour or JS. |
| `.story-row`, `.story`, `.story__ring`, `.story__label` | Horizontal scroll row of 76px circles. Each has a gradient ring (brand to orange to pink), a white inner circle with initials or an icon, and a white label below (inside the band) or an ink label (outside it). |
| `.hero-card` | White card, `--radius-xl`, `--shadow-float`, with 2 stacked "ghost" layers peeking underneath (`::before` / `::after`, slightly narrower, lower and lighter). Holds `.pill-label` (grey pill with a dark dot and a bold label), an optional `.round-icon-btn` top-right (light grey circle), a muted caption, a `.big-number`, and a `.btn-dark` pill CTA bottom-right with a "→" arrow icon. |
| `.quick-actions`, `.quick-action` | 4 per row on phones, 6 on desktop. Each is a 72px white circle with `--shadow-card` and a 28px primary-colored icon, with a 2-line muted label centered below. |
| `.section-head` (`h2` + `.section-sub` + `.see-all`) | Big 26px/800 title, muted subtitle below ("3 recommended projects"), and a bold primary "See all" link aligned right. |
| `.seg-progress` | Optional thin segmented progress bars (3 segments, active one primary). |
| `.list-card` (`__icon`, `__body`, `__title`, `__sub`, `.chev`) | One white rounded (`--radius-lg`) row card with `--shadow-card`. A 56px `--color-chip` circle holds a primary icon, then a bold title, a muted subtitle, and a chevron on the right. The whole card is a link. |
| `.list-group` | One white card containing rows separated by inset hairline dividers. Each row has a 56px colored icon circle with a white glyph (`.icon-circle--brand/--orange/--blue/--pink/--slate/--green`), a bold title truncated with an ellipsis, a muted subtitle and a chevron. |
| `.action-tile` (`--brand/--blue/--pink/--orange`) | Full-width gradient card with `--radius-lg`. A 64px translucent white rounded-square icon on the left, a white bold title plus subtitle, and a white "→" on the right. A small value can sit top-right (for example "92%"). |
| `.grid-tile` (`--brand/--orange/--blue/--pink/--slate`) | 2 columns on phones, 3–4 on desktop. A tall gradient tile with `--radius-lg` and 2 big translucent decorative circles in a corner. It shows a big 84px translucent circle with a white icon, a bold white title, a status line with a colored dot ("● Open", or white "Currently closed"), an optional corner badge (dark translucent circle with a lock or clock icon) and an optional `.pill-tag` (translucent white pill). |
| `.segmented` (`__item`, `.is-active`) | Grey pill track; the active item is a white pill with a shadow. Built from links or radio labels and used for filters such as All / Pending / Accepted / Rejected. |
| `.chip-filter` (`.is-active`) | Outlined pill (1.5px `--color-primary-100` border) with an optional icon. When active it is filled `--color-primary` with white text. Chips sit in a horizontal scroll row. |
| `.search-pill` | Search field with a `--color-chip` background, `--radius-pill`, a search icon on the left and no border. |
| `.pct-pill` (`--brand/--danger/--warning/--success`) | Small tinted pill with bold colored text, for example "51.1%". |
| `.bar` + `.bar__fill` (color modifiers) | 10px-tall rounded track (`--color-chip`) with a rounded colored fill. |
| `.big-number` + `.big-number__unit` | Large figure with a smaller unit after it. |
| `.menu-list` (`__item`, `__icon`, `.chev`, `--danger`) | Rows: 28px primary outline icon, 20px/500 label, primary chevron. `--danger` makes the icon, label and chevron red ("Sign out"). |
| `.avatar-xl` + `.avatar-edit` | 160px grey circle with white initials (the placeholder look), plus a 52px white circle edit button overlapping its lower-right edge. |
| `.btn` | Pill buttons: `.btn-primary` (filled), `.btn-dark` (ink pill with an arrow, the "Refill" look), `.btn-outline` (primary outline pill with an icon, the "My Orders" look), `.btn-ghost`, `.btn-danger`, sizes `.btn-sm` / `.btn-lg` / `.btn-block`. |
| `.plus-squircle` | 44px primary-tinted squircle with a primary "+" icon, used as a compact "view / apply" affordance on cards. |
| `.badge-count` | Red bubble with white bold text ("9+") pinned to an icon. |
| `.status-dot` (`--open/--closed/--pending`) | Small colored dot before a status word. |

Existing contract classes (`.card`, `.badge-*`, `.alert-*`, `.table`, `.form-*`, `.chip`, `.meter`,
`.stats-grid`, `.empty-state`, `.muted` ...) stay and are restyled to match:
- cards use `--radius-lg`;
- inputs look like the PIN field: a grey `--color-chip` field with `--radius-md` and a bold small label above it;
- tables sit inside cards with roomy rows;
- badges are pills.

## 4. Page mapping

**FE-1**
- **Landing (`index.html`)**
  - Tall curved band hero: big question headline "Which startup will you build next?", a muted-white subline, and Sign in / Create account pills.
  - Below it: a `.grid-tile` row explaining the flow (Skills → Requirements → Trigger → Notification), stats as `.action-tile`s or a stats grid, and featured projects with FE-2's `project_card`.
- **Login / Register**
  - Band titled "Sign in" / "Create account".
  - The form sits in a centered `.hero-card`-style sheet that overlaps the band, with PIN-style grey inputs and a full-width primary pill submit.
  - Demo accounts appear as a `.list-group` (icon circle with initials, name, note, chevron). Clicking one fills the email field and kind with JS.
- **Profile (`students/profile.html`)**
  - Curved tall band with a centered `.avatar-xl` (initials), the name, "Student #id" and the email.
  - Then a `.menu-list` of in-page anchors: Edit info, Skills, Interests, Endorsements, Notifications, Sign out (danger).
  - Then each section as cards:
    - skills: `.list-card`-like rows with a 5-step meter and edit/remove controls;
    - interests: chips with "×";
    - endorsements: `.list-group`.
- **Student public profile**: same header pattern without the edit button. The faculty endorse form sits in a card.
- **Students directory**: band "Students", `.search-pill` plus filters, results as `.list-group` rows (initials circle, name, top skills, chevron), pagination.
- **Notifications**
  - Band "Notifications" with a "Mark all read" white pill.
  - `.segmented` All / Unread.
  - `.list-group` rows: icon circle color per type (match = brand, application = blue, team = orange, system = slate), message, muted relative date, an unread dot, the mark-read action and a link to the project.
- **Skills catalog**: band "Skills" with a curved bottom, `.chip-filter` row of categories (anchors), and per category a card listing the hierarchy (indent by depth) with `.pct-pill` counts.
- **Errors**: centered sheet with a big code, a message and a primary pill back to home.

**FE-2**
- **Student dashboard**
  - `app-band--tall` with `.greeting` ("Good evening," / full name / "Student #id").
  - A `.story-row` of the user's teams (initials of the team name, label = team name; links to the project). If there are no teams, show skill-category or quick-filter stories linking to `projects.list` filters available in the contract.
  - `.overlap` `.hero-card`: pill label "● My applications", caption "Pending applications", a big number, an accepted count line, and a `.btn-dark` "→ Find projects".
  - `.quick-actions`: Browse projects, New project, My applications, Notifications, Skills, Insights.
  - Section "Recommended for you" (subtitle "N matching projects", see all → projects list with the matching filter) with project cards.
  - Section "Recent notifications" as a `.list-group` with type-colored circles.
  - Section "My projects" as `.list-card`s (title, "N pending applications", chevron to manage).
  - Section "My teams".
- **Faculty dashboard**: the same shell with greeting "Dr. …", a hero card for endorsements given, quick actions (Students, Projects, Skills, Insights), sponsored projects as cards, and recent endorsements as a `.list-group`.
- **Projects list**
  - `app-band--curved` with the headline "Which project will you join?" in the band hero, and a `.btn-outline` "My applications" pill under the curve.
  - Then a `.search-pill` keyword field, a `.chip-filter` row (type: Student / Startup, status, "Matches my skills" with a sparkle/flame icon, sort), and the skill select styled like a pill.
  - Results grid of project cards.
- **Project card (`_project_card.html`)**: GoDine/menu-card hybrid.
  - Rounded white card (`--radius-lg`) with an inner cover area (`--radius-md`) holding a gradient by type (startup = brand gradient, student = blue gradient; completed = slate) and a big translucent circle icon.
  - The cover has overlay pills: a white pill with a people icon and the application count ("12+" style), and a `.pct-pill`-style white pill with the match %.
  - Lock or clock corner badge for non-open status.
  - Below the cover: bold title (2-line clamp), muted subtype / sponsor line, skill chips ("+N"), and a bottom row with the deadline in bold primary text on the left and a `.plus-squircle` link on the right.
- **Project detail**
  - Flat band with a back arrow and the title.
  - Overlap hero card: type/status pills, the match score as a big number with a `.bar`, and the CTA (`.btn-dark` "→ Apply" / status pill / owner buttons).
  - Requirement rows as a `.list-group`: skill, "min 3 · you 4", met/not-met pill, mandatory tag.
  - Teams as cards with member rows.
- **Project form**: flat band "New project" / "Edit project"; sections as cards; PIN-style inputs; type as a `.segmented` radio; requirement rows as `.list-card`-style rows with selects; "Add requirement" as a `.btn-outline`; a sticky full-width primary pill submit on phones.
- **Manage**: flat band with a back arrow, then `.action-tile`s for the counts (pending = orange, accepted = brand, rejected = pink), then applications as cards (avatar initials, name, match `.pct-pill`, date, accept form in an expandable area, reject `.btn-ghost`), then teams with member rows and the create-team form.
- **My applications** (Transactions-screen pattern)
  - Curved band titled "Applications".
  - 3 `.action-tile`s: Browse projects (brand), Pending N (blue), Latest decision (pink, showing the project and status).
  - Then a card "Application breakdown" with a `.segmented` filter (All / Pending / Accepted / Rejected, client-side JS filter with no extra backend data), the `.big-number` total, and rows like the spending breakdown (icon circle, project title, applied date, status `.pct-pill`, withdraw button).
- **Insights**: band "Insights"; row counts as `.quick-actions`-style circles or a stats grid; each query as a card with a section-head, the result table, `.bar` visualizations (fills colored brand/orange/blue/pink in turn), and SQL in `<details>`.

## 5. Icons
Inline SVG outline icons (24px viewBox, `stroke="currentColor"`, stroke-width 2, round caps),
drawn in the templates or macros. No icon fonts and no external files. FE-1 exposes `icon(name, size=24)` in
`_macros.html`, covering at least: home, folder, send, user, bell, grid, search, plus, arrow-right,
chevron-right, chevron-left, check, x, lock, clock, users, star, sparkle, flame, edit, log-out,
mail, calendar, award, layers, chart, filter, eye, trash. FE-2 may import it or keep its own
`projects/_icons.html`.

## 6. Accessibility
- Every icon-only button has an `aria-label`.
- The count badge has visually hidden text ("N unread notifications").
- Visible focus rings: 3px `--color-primary-100` plus a 2px `--color-primary` outline.
- White on `#6b26ff` passes AA. Use `--color-primary-700` for small primary text on white.
- Honor `prefers-reduced-motion`.
