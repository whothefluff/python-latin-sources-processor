# Pipeline Data Contract

This contract defines the invariants guaranteed by the CSVs exported from this pipeline.
Downstream consumers (e.g., the Flutter reader app) rely on these rules
to build their match domains, frequency counts, and dictionary joins.

## 1. Skeleton Identity

In `work_contents.csv`, the `word` and `macronizedWord` columns MUST have identical character skeletons.

* **Digraphs:** Ligatures like `æ/œ` are normalized to `ae/oe` in the pipeline *before* macronization.
  One character (`æ`) becoming two (`ae`) downstream would break substring math for enclitics and bitmasks.
* **Ictus:** The acute that some editions put on a vowel to mark the ictus (Plautus's `audácior`)
  is taken out of `word` *before* macronization,
  and `ictusBitMask` keeps where it was: bit N for the Nth letter of `word`, `0` for a token without one.
  It only marks vowels, never `j` or `v`.
  Subdivision names keep the edition's text, with its acutes.
* **Renditions:** `italicBitMask`, `boldBitMask`, `overlineBitMask` and `boxBitMask`
  keep where the edition prints a token in italics, in bold, overlined or in a box:
  bit N for the Nth character of `word`, punctuation included, and for both letters of a ligature's `ae` or `oe`,
  `0` for a token with none.
  Where a rendition starts or ends inside a token, only the characters that it covers have their bit:
  `nepos` with `pos` in italics has an `italicBitMask` of 28.
  An overline multiplies a numeral by a thousand and a box by a hundred thousand,
  so a token with either is a numeral (`tokenType` 3).

## 2. Match Domain Casing Rule & Morphological Uniqueness

Any time a base/dictionary form is exported
(specifically `form` and `macronizedForm` in the `MorphologicalDetails` and `MorphologicalDetailInflections` CSVs),
it MUST follow a strict 2-shape casing rule:

* If its item is proper: `Capitalized` (Title Case).
  An item is proper when its lemma, its `sublemma` or else its headword (`dictionaryRef`), is capitalized
  and at least one of the inflections it keeps (after overrides and exclusions) is a `noun` or an `adjective`.
  Proper adjectives (`Atticus`, `Thessala`) are capitalized and keep `partOfSpeech = adjective`.
  The items of `Horae`, a sublemma in the entry of `hora1`, are capitalized too.
* Otherwise: `lowercase`.
  An interjection whose headword is a name (`hercle` → `Hercules`) is not proper.

One word can therefore have items under both shapes (`hercules`, the interjection, and `Hercules`, the noun).

**Sublemmas:** `sublemma`, in `morphological_details.csv`,
is the lemma that an item belongs to when L&S gives it inside the entry of its headword,
and empty for the entry's own lemma.
`dictionaryRef` and `sublemma` together are the lemma.
The form `Dardaniae` belongs to three lemmas, with an item for each:
Dardania under `Dardani`, and Dardania and Dardanius under `Dardanus1`.

**Number Words:** `morphological_details.csv` ends with `isNumberWord`:
`True` where the entry of an item is a number word's, a cardinal, an ordinal, a distributive or a number's adverb,
and `False` for every other item and for an unknown word.
The form `decimam` has an item of each kind:
the ordinal `decimus1` with `True`, and the noun `decima` with `False`.

**Numerals of Several Words:** The whole `form` of such a numeral (`ducenta quadraginta`)
has only the analyses of its first word as a number word,
and each of its words has a `form` of its own beside it (`ducenta`, `quadraginta`), with every analysis.
A word of any numeral has an item whose `isNumberWord` is `True`, unless Morpheus doesn't know the word.

**Uniqueness Guarantee:** The morphological pipeline analyzes unique word formations based on this canonical casing.
It will *never* export separate duplicate rows for surface casing variations (e.g., `fabula` vs `FABULA`).
The downstream reader handles surface-casing searches dynamically,
so duplicate morph entries provide no benefit and violate the data model.

**Detached Enclitics:** An enclitic split off in `work_contents.csv` has its analyses under its own `form`,
with a hyphen in front: the *ne* of *tune* is `-ne`, apart from the word `ne`.

## 3. Expansions and Enclitics

In `work_contents.csv`:

* **Expansion Format:** The `expansion` column is exported display-cased and macronized (e.g., `Mārcus`, not `marcus`).
* **Words Printed Short:** A word (`tokenType = 1`) has an expansion when it's printed short: its whole word.
  Plautus and some other poets join es ("you are") to the word before it, and leave letters out:
  locutus es as `locutu's`.
  Such a contraction is three tokens:
  the words locutu (expansion `locūtus`) and s (expansion `es`), with `'` between them.
  A word whose first letters the edition tags as a numeral is printed short too:
  `<num>c</num>virali` is one token, the word cvirali (expansion `centumvirālī`).
  A word that a poet divides between two verses is printed short too.
  Catullus's `ulti-` at the end of 11.11 and `mosque` at the start of 11.12 are three tokens:
  the word ulti (expansion `ultimōsque`), the hyphen, and mosque, of type 6 and with no expansion,
  so the word counts once, at its start.
  An enclitic stays inside the expansion: `ultimōsque` is one form, and neither part has an `enclitic`.
  A word printed short has a certain macronization, mask 0, as every token with an expansion has.
  The rest of a divided word has one too (`mōsque`): the end of the word's expansion, in the edition's letters.
* **Numerals:** A numeral's expansion is a form of the words of its value,
  by [`whothefluff/latin-numerals`](https://github.com/whothefluff/latin-numerals), with a capital or without one:
  the number's cardinal, ordinal, distributive or adverb, in the case and the gender of its sentence
  (`tertiam decimam` for the `XIII` of `legionem XIII`).
  The form is written by hand for each occurrence, and no work is exported with a numeral whose expansion is none.
* **Values of Numerals:** `work_contents.csv` ends with `numeralValue`:
  the Arabic value of a numeral (`tokenType = 3`), by the same package, and empty for every other token.
  It's the value of the print, an overline and a box included, whatever the form of the expansion:
  the `XIII` of `legionem XIII` has 13 beside `tertiam decimam`, and both `XXIIII` and `XXIV` have 24.
* **Mutual Exclusivity:** A single token will *never* have both an `expansion` and an `enclitic`.
* **Which Enclitics:** Only the endings listed in [`ENCLITICS.md`](ENCLITICS.md) are split off.

## 4. Token & Sentence Tracking

In `work_contents.csv`, every chunk of text is assigned a `tokenType`:

* `1`: Word (Alphabetic text categorized as a "normal" word)
* `2`: Abbreviation (e.g., 'M', 'Ti'), whose period is a punctuation token after it that ends no sentence
* `3`: Roman Numeral (e.g., 'XII', 'MDCCLXXVI', 'IIII')
* `4`: Punctuation
* `5`: Editorial Mark (e.g., '†', '*')
* `6`: Other, a token that is no Latin word of its own
  (e.g., unrecognized alphanumeric mixes, every word of another language than Latin, a lost passage,
  and the rest of a word divided between two verses)

**Editorial Marks vs. Supplementary Ranges:**

* `TokenType.EDITORIAL` is strictly for **literal characters present in the text stream**
  as if they were part of the normal text.
* Annotations that span ranges of text (like `<note>`, `<del>`, or `<gap>`)
  and that are stored in `work_content_supplementary.csv`
  may or may not be accompanied by editorial tokens.

**Quotation Marks and Apostrophes:** Each is a punctuation token of its own,
but for the apostrophe of an abbreviation such as `M'`, which is in its token.
Quotation marks are typographic, “ ” ‘ ’, and every apostrophe is the straight `'`: `locutu's`, `talin'`.
A quotation that the edition tags gets marks of the work's pair, and of the other pair inside another quotation.
A speaker's words that the edition tags (a `<said>` that names its speaker) get none.

**Code-Switches:** A code-switch is a passage in Greek, or in Punic in Latin letters, inside the Latin text,
and none of Latin's rules applies to it.
Greek is stored in Greek script, even where the edition types it in beta code (`e)mfatikw/teron` is `ἐμφατικώτερον`),
in a note's text too.
A word in a code-switch is a run of letters that keeps their combining marks, Greek's elision sign `᾽`
and any hyphen between two of them (`παρ᾽`, `ych-ibarcu`).
It's a token of type 6, spelled exactly the way that the edition prints it,
with no `properNounState`, no expansion, no macronization, and no `j` or `v` from Morpheus.
A sign in a code-switch is a token like any other, and `.`, `!` and `?` end a sentence there too.
A `’` or a `'` there is always an apostrophe, whatever stands around it.
A `LANG` row covers each code-switch (section 7).

A note's text, in `work_content_supplementary.csv`, is kept as the edition prints it:
a straight `"` or `'` stays straight,
and a `<q>` in a note gets no marks (`originally <q>first-fruits.</q>` is stored `originally first-fruits.`).
Why: nothing splits a note into tokens or reads its marks, so a straight mark there changes nothing but how it looks;
and the rules above don't fit notes, many of them in the editor's English,
whose possessives (`Slater's note`, `Pol.'s reading`) put a `'` after a letter,
where only an answer by hand tells an apostrophe from a closing mark.
In canonical-latinLit @ `95be52a`, 358 of the 126,501 notes in the Latin editions have a straight mark,
and 154 hold a `<q>`.
Marks for them wait for a use of notes that needs them.

**Indexing & Casing Rules:**

* `wordIdx` increments if and ONLY if `tokenType <= 3`.
  Punctuation and editorial marks export a null/empty `wordIdx`.
* `tokenType == 2` (Abbreviations) have the `properNounState` of their expansion, which is written by hand:
  1 where it starts with a capital (`L`, `Lūcius`), 0 where it starts with a small letter (`S`, `salūtem`).
  So one spelling can have both (`S`, `Spurius`).
* `tokenType == 3` (Numerals) are forced to `properNounState = 0`.
* A word with an expansion keeps a word's `properNounState`.

**Numeral Collisions:**
Valid Roman numerals often collide with valid Latin words (e.g., 'I', 'VI', 'DI').
No token is a numeral or a word by a guess.
[`whothefluff/latin-numerals`](https://github.com/whothefluff/latin-numerals) recognizes a numeral
by its spelling and by the edition's marks: a `<num>`, an overline, a box, and a place alone in a heading.
Each occurrence of a spelling that could be a numeral or a word has its class,
`tokenType = 3` or `tokenType = 1`, written by hand in its work's configuration.
No work is exported with such a token without its class, or with an unrecognized numeral.
A numeral that the edition tags is one token, whatever its `<num>` holds:
its `word` has one space between two printed groups (`ciↄ ciↄ ciↄ`, `∞ iↄ ccc`), the only `word` with a space,
and the space has its bit in the rendition masks like any other character.

**Abbreviation Collisions:**
A known abbreviation before a period can be a whole word too
(`Id.` for Idus or the pronoun id, `Non.` for Nonae or the adverb non).
Each occurrence of such a spelling has its class,
`tokenType = 2` or `tokenType = 1`, written by hand in its work's configuration.
No work is exported with such a token without its class.

**Numerals' Periods:**
A period after a numeral can end its sentence or stand inside it (`Legionis VIIII. et X. milites`).
Each occurrence has its class, a new `sentenceIdx` after the period or the same one,
written by hand in its work's configuration.
No work is exported with such a period without its class.

## 5. Letters i/j and u/v

Word tokens in `work_contents.csv`, their macronizations and the `TITL` names in `work_content_subdivisions.csv`
write consonants as `j` and `v` and vowels as `i` and `u`, as Morpheus spells them,
so they compare directly with the morphology forms:

* **Edition First:** Where the edition tells the two letters apart (u and v in the bundled Phaedrus), its letter stays.
* **Morpheus Fills In:** Where it prints one letter for both (i), Morpheus's spelling of the word decides.
  A word that no analysis spells with its other letters, or that analyses spell in more than one way,
  keeps the edition's letter.
* **Edition Letters:** `works.csv` records what the edition printed, so the reader can show it:
  `uvLowercase` (`uv`, `u` or `v`), `uvCapitals` (`UV`, `U` or `V`),
  `ijLowercase` (`ij`, `i` or `j`) and `ijCapitals` (`IJ`, `I` or `J`).
  Two letters mean the edition tells them apart; one letter stands for both.
* **Configured Spellings:**
  A printed word listed in the work's `WorkConfiguration.spellings_beyond_the_letter_convention_by_printed_word`
  is replaced by the spelling it maps to, in word tokens and `TITL` names, before Morpheus and the macronizer see it.
  It's for words that the rules above leave wrong:
  where `letter_convention.uv_lowercase` is `uv`, the edition's v stays (Edition First),
  so `Mercvrivs` becomes `Mercurius` only if the map has `'Mercvrivs': 'Mercurius'`.
* **Hand-Written Data:** Expansions and override analyses are written the same way by hand.

## 6. Subdivisions

In `work_content_subdivisions.csv`:

* **Types:** `BOOK`, `POEM`, `PROL`, `EPIL`, `CHAP` (a chapter),
  `SECT` (a section of a chapter, of a book, of a letter, of an oration or of the work), `ACT`,
  `SCEN` (a scene of an act), `LETT` (a letter, whose `TITL` is its greeting),
  `ORAT` (an oration, a speech of a collection), `LGRP` (a group of lines, `<lg>`),
  `SPCH` (a speech of a play, `<sp>`, or of a prose dialogue, whose `TITL` is its speaker), `TITL`, `VERS` and `PARA`.
* **What holds what:** a book holds poems, chapters, sections, letters, or its own verses, line groups and paragraphs;
  a chapter, sections, or paragraphs, verses and line groups;
  a section, paragraphs, verses and line groups;
  a letter, sections, or its own verses, line groups and paragraphs;
  an oration, sections;
  a poem, poems or its own verses, line groups, speeches and paragraphs.
  One that holds paragraphs holds a prose dialogue's speeches too, each a `TITL` with its speaker's label and a `PARA`.
  One that holds books, poems, chapters, sections, acts, scenes, letters or orations holds them all of one kind,
  and no verse, line group, speech or paragraph of its own.
  A paragraph can hold verses, line groups and the paragraphs of a quotation, each a row inside its row,
  over tokens that are the paragraph's too,
  and a quote that the edition indents, with text and no block inside, is such a paragraph.
* **The roots** are all of one type:
  books, chapters, sections, acts, poems, letters or orations,
  or the verses or the speeches of a work that its edition doesn't divide.
  A prologue or an epilogue counts as a poem or an act:
  a play's prologue is an act that the configuration types `PROL` by its n, like Amphitruo's,
  and an edition's `prologue` or `preface` a poem typed `PROL`, like Persius's or the Psychomachia's.
* **`cnt`:** a subdivision's position among its siblings of the same type, from 0, whatever the edition numbers it.
* **`name`:** the text of a verse, a paragraph or a title, and for a division the text of the title that heads it.
  It has one space for each run of whitespace in the edition and between each two headings of one title,
  and none around it: whitespace in the XML is layout.
  Where the edition marks a passage as lost, it has `[...]`,
  and a verse or a paragraph that is only a lost passage is named `[...]`.
  The contents have no such mark: there a lost passage is a token with no word.
  A `TITL`'s own name is spelled like its tokens (section 5),
  and split the way that text splits into tokens, it's their words, in order,
  with a code-switch split by its own rules (section 4).
  The division that it heads keeps the edition's spelling.
  A `VERS`'s or a `PARA`'s name, split the same way with each `[...]` as one token,
  has as many tokens as its row has between its `fromIndex` and its `toIndex`,
  with each `[...]` at a lost passage's token.
  A paragraph's name holds the text of the verses and paragraphs inside it, in place.
* **`editionLabel`:** the subdivision's TEI `n`, preserved as text.
  Books, poems, prologues, epilogues, chapters, sections, acts, scenes, letters, orations and verses have one
  (`1`, `appendix`, `prologus`, `14a`, `3ff`, `pr`), and other subdivisions none,
  but a verse that prose quotes has none either:
  one inside a paragraph, or straight in a section or a chapter, line groups aside.

## 7. Supplementary Rows

In `work_content_supplementary.csv`, a row covers the tokens from its `fromIndex` to its `toIndex`,
and its `val` holds, by its `typ`, one of these:

* `NOTE`: a note's text, over the words of its lemma
  or else over its block, the innermost verse, line group or paragraph around it;
  a division's note, or its heading in English or another language that isn't read, over the division;
  and a letter's dateline, where and when the editor dates the letter, over the letter,
  with nothing for a lost passage in it.
* `GAP`: the reason why a passage is lost, `lost` or `omitted`, over its token, which has no word.
* `LANG`: the language of a code-switch, over its tokens:
  `grc` for Greek and `xpu-Latn` for Punic in Latin letters.
  A code-switch is the outermost element in its language, with everything inside it:
  the marks of a quotation in it, a lost passage between two of its tokens,
  and the verses of a line group or of a quote straight in a division in it.
  So two `LANG` rows of a work never share a token.
* `WORK`: the work that a title in the text names, over the title's words:
  the URN of the work's edition (`urn:cts:latinLit:phi0474.phi040.perseus-lat2` for Cicero's `Oratore`),
  or the title's words, one space between each two, where the corpus lacks the work.
* `DATE`: the `when` of a date in the text, over the date's words,
  or of a date in a letter's dateline, over the letter, character for character: `-0065`.
  So `val` is text in every row.
* `BIBL`: the source that the edition gives for a quotation, over the quotation's words,
  with a lost passage between two of them and none at either end, across its parts in a division too.
  Where nothing marks the quotation's end, the row is over the token after the source's place,
  or over the one before it at its block's end (`Eph. IV, 30.`).
* `REND`: `blockquote`, over the tokens of a quote, or a `<foreign>`, that the edition indents, lost passages included,
  with the marks and signs that belong to the blocks at its edges,
  so that it covers every token of the rows inside it.
  One straight in a division covers the verses and paragraphs inside it.
* `EDIT`: what the editor marks, over its tokens:
  `addition`, `deletion`, `correction` or `sic`, a verse or a paragraph marked for deletion as a whole among them;
  and the other reading of a `<choice>`, after a space:
  `regularization aer` over `aër`, a spelling that the edition regularizes,
  and `misprint Exempium` over `exemplum`, the correction beside the edition's misprint.
  So `val` starts with one of six words, and whatever follows its first space is a reading.
  A type of its own and no `NOTE`, since a mark styles its tokens where a note is text to read,
  and a word for each, since a reader matches its word in a closed list, like `LANG`'s and `REND`'s.
* `MLST`: the start of a unit of a numbering beside the divisions, over the first token after its milestone,
  a lost passage's too:
  `section` or `chapter`, a space and the milestone's n (`section 2`, `chapter 18`, `section 1a`),
  never inside a division of its own unit or inside a note,
  and `line`, a space and its n, for a line of Plautus's or Terence's old count by act and scene (`line 15`).
  The n is the edition's text, like a division's `editionLabel`.
  A milestone with no token after it in its block is over the first token of the next block,
  so several rows can share a token, and one after the edition's last token has no row.
  Its name is TEI's milestone, whose class takes in the line break too.
  A row of this file, the shape of an empty `<bibl>`'s, needs no table, CSV or importer of its own.
  It's no subdivision, since a section or a chapter can start inside a paragraph, after its text,
  and a chapter can run across the divisions of the sections:
  Pro Archia's chapter 4 starts inside section 6 and ends inside section 9.
  It marks a start and no range, since a unit ends at the next restart of its numbering, with no attribute for it:
  a range to the next milestone of its unit would take in the headings between two books.
  A line is the edition's own break, and another print can divide a scene's lines otherwise,
  so a citation by act, scene and line can land a break or so away from its words.

## 8. Roman Days

In `work_content_roman_days.csv`, a row is one day of a Roman date in the text.
Its `fromIndex` and `toIndex` cover the day's continuous phrase, including an abbreviation's period,
ante diem, diem, prīdiē, postrīdiē, `posterum diem`, the count, its `ante` and any month in that phrase.
The phrase includes the intervening word in `Idus quoque Martiae` and in `pridie autem Kalendas Ianuarias`,
and excludes a preceding preposition
(`ad Id. April.` gives `Id. April.`).
A day word with an enclitic covers its whole token (`Idusque Martias`).
A month elsewhere in the text can belong to the day without extending its span.
In `Kalendis ei denique Martiis`, the row covers `Kalendis` alone and gives 1 March.

* **`position`:** the day's place among the days of its words, from 0.
  Livy's `ante diem quartum et tertium et pridie idus Novembres` has three rows over the same tokens,
  and Petronius's `III. et pridie kalendas Ianuarias` two.
* **`reference`:** the day that the words count from:
  `kalends`, `nones` or `ides`,
  or a festival, `terminalia`, `quinquatrus` and `parilia` with a fixed day,
  `compitalia` and `ludi apollinares` without one.
* **`referenceMonth`** holds the reference's month, from 1 to 12, or 13 for the intercalary month.
  An empty field marks a festival without a fixed day or a reference without an assigned month (`a. d. iii Kal.`).
  Each day without a month in its phrase has its month by hand in the work's configuration,
  or an explicit `None` where the text names no month of the calendar (`dictis a Marte Kalendis`),
  so an empty field never hides an unread month.
  One of Commodus's months has its number in the year (`nonis Piis`, 4).
  A linked count inherits the reference month of the earlier day.
* **`offsetDays`:** the day's distance from its reference,
  0 for the reference itself, -1 for prīdiē, +1 for postrīdiē and `posterum diem`
  and 1 - n for a count of n (`a. d. V. Kal. Apr.` is -4, and `VI diebus ante Maias idus` -5).
  A second reference after a counted day has that day's distance, in a row over its own words:
  `postridie kalendas quoque ac nonas` has one over `postridie kalendas` and one over `nonas`, +1 each.
* **`month` and `dayOfMonth`:** the day in the Roman calendar of its own year, with 13 for the intercalary month,
  and never a day of the Julian or the Gregorian calendar laid back over the centuries.
  Five calendars give a day its results:
  the Republic's common year, its years with an intercalary month after the 23rd or the 24th of February,
  and the Julian common and leap years.
  Where they give a day with its month more than one result, the work's configuration chooses one, or none;
  with none, each column keeps the value that all the results share, and is empty otherwise.
  `pridie Kal. Ianuarias` is 29 December in the Republican calendar and 31 December in the Julian one,
  so without a choice its row has the month 12 and no day.
  A day without its month keeps what every month gives it: a bare `Kalendis` is the 1st.
* **`isApproximate`:** `True` where `circiter` or `circa` stands inside the day's words or right before them,
  or where `sub` stands right before them (`sub Kal. Iul.`), and `False` otherwise.
* **`isAnAlternative`:** `True` where `vel` or `aut` joins the counts of the day's words,
  so the text means one of their rows and not all (`nonum vel octavum Kalendas Iulias`, 23 or 24 June),
  and `False` otherwise.
* A count whose reference day stands before it, `a. d. vii Actium` after `a. d. viii Id. Nov.`,
  takes the reference and the month of a day before it in its letter, by a link in the work's configuration.
* The rows change no token, and stand apart from the `DATE` row of a `<date>` over the same words.
