# Tag Rules

This document captures the tag normalisation, filtering and merge rules used for
this collection. It is intended as a reference for replicating the same
behaviour during ingestion.

## Ingest pipeline

```text
normalise
→ reject Asian scripts
→ reject over-length
→ strip generic/denied
→ match existing name
→ match existing alias
→ correct known typo
→ merge standalone plural
→ map foreign name if known
→ otherwise create only if useful and non-person
```

## 1. Normalise the text

- Trim and collapse whitespace.
- Replace hyphens with spaces.
- If the whole tag is lowercase, title-case each word.
- Preserve intentional mixed case and acronyms.

Examples:

```text
big-tits        → Big Tits
big tits        → Big Tits
18-year-old     → 18 Year Old
big-titty       → Big Titty
DP              → DP
```

## 2. Reject unusable scripts

Drop the tag entirely if it contains East, South or Southeast Asian scripts:

- Han, Hiragana, Katakana, Bopomofo
- Hangul
- Thai, Lao, Khmer, Myanmar, Tibetan
- Devanagari and other Indic scripts

Examples:

```text
巨乳       → drop
素人       → drop
フェラ     → drop
ไทย        → drop
```

## 3. Enforce length limits

Drop tags that exceed:

```text
max 4 words
max 30 characters
```

Examples:

```text
Bondage Blowjobs And Face Fucking   → drop
This Is A Very Long Sentence Tag    → drop
Double Penetration (DP)             → keep
```

These are configurable:

```toml
[stash]
max_tag_words = 4
max_tag_chars = 30
```

## 4. Collapse duplicates and match aliases

- Case-insensitive duplicate names collapse.
- If the normalised tag matches an existing tag name, use that tag.
- If it matches an existing **alias**, use the alias owner instead of creating
  a new tag.
- Never create `Big Cock` when `Big Cock` already exists as an alias of
  `Big Dick`.

## 5. Apply the deny / relevance filters

Reject generic or non-topical tags:

- `hd`, `hardcore`, `sex`, `porn`, `xxx`, `video`, `adult`
- Tags shorter than 3 characters, except allow-listed ones like `dp`
- Tags containing a performer or studio name
- Banned studios such as `GET FULL VIDEO`

## 6. Merge standalone plurals

Merge only when the **entire tag** is a plural/singular variant:

```text
Creampies  → Creampie
Hotties    → Hottie
Amateur    ← amateurs
Lesbian    ← lesbians
```

Do **not** rewrite plurals inside descriptive phrases:

```text
Anal Creampies          → keep
Best Blowjobs Ever      → keep
18 Year Old Amateur     → keep
```

## 7. Correct only high-confidence misspellings

Correct clear typos, then merge if the corrected name already exists:

```text
Amater     → Amateur
Amatuer    → Amateur
Blojwob    → Blowjob
Deepthoat  → Deepthroat
Theresome  → Threesome
```

Never auto-correct names or valid words:

```text
Tommy → Mommy      ✗
Winter → Winner    ✗
Summers → Summer   ✗
Boots → Boobs      ✗
Month → Mouth      ✗
```

## 8. Map foreign-language tags, not duplicate them

- Map existing foreign tags to the English canonical tag.
- Keep the original foreign name as an **alias**.
- Drop Asian-script tags rather than aliasing them.

Examples:

```text
Анал            → Anal Sex      (alias Анал)
Большие Сиськи  → Big Tits      (alias Большие Сиськи)
Минет           → Blowjob       (alias Минет)
مصري            → Arab          (alias مصري)
هندي            → Desi          (alias هندي)
```

## 9. Person-name tags

- Only match against a performer's **primary name**, never aliases.
- Only handle multi-word names.
- If every scene with the tag already has that performer, delete the tag.
- If scenes are missing the performer, link the performer first, then delete
  the tag.
- Skip ambiguous names and generic phrases.

Examples of safe person-name tags:

```text
Alex Legend
Angela White
Mick Blue
Sara Jay
```

Examples that must **not** be treated as person tags:

```text
Beautiful Girls
Blonde Bombshell
Brunette Babe
Pure Taboo
Part 1
```

## 10. Category tags are protected

Never merge, rename or delete a category-organising tag. These are tags that
have children, such as `Acts`, `Themes`, `Clothing`, `Locations`, `People`,
`Breasts`, `Face` and `Ass`.

Before any tag merge or delete:

1. Query the tag's `child_count`.
2. If `child_count > 0`, **stop** and leave it alone.
3. Do not park a category tag in `Unused` or any other catch-all tag.
4. Do not merge a parent into a leaf just because the parent has zero direct
   usage; zero-use category tags are still structural.

Merging a parent destroys or orphans its child links. If hierarchy is damaged,
restore the parent and its children rather than treating it as an unused tag.

## 11. Merge mechanics

When merging anyway:

1. Prefer the tag with a StashDB ID as destination.
2. Otherwise prefer highest usage.
3. Add every source name and alias seen to the destination.
4. Transfer all source Stash IDs.
5. Merge sources into the destination.
6. Verify source scenes now reference the destination.
7. Ensure the destination retains all aliases and Stash IDs.

## 12. Keep numeric/unit tags as labels

Do not title-case units into nonsense. Leave tags like:

```text
2d, 3d, 3sum, 4p, 18yo, 1080p
```

Standardise them separately if desired, e.g. `2D`, `3D`, `18YO`, `1080P`.
