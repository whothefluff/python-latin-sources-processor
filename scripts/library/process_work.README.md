# README for process_work.py

This module processes the TEI XML source text of a work.
What is specific to the work's edition is in the work's own script in `scripts/library/item/`,
which runs this module with it:
the work's name, its author's, its edition's CTS URN, the letters that the edition prints,
the corrections that its tokens need, its own abbreviations and its author's, and its about and image files.
Neither name is the header's:
some headers have no Latin title, and others only the printed book's, such as `Vitae` for each of Nepos's lives,
and an author's name there can start with his praenomen, such as `T. Maccius Plautus`,
which puts him under T in a list of authors.
Phaedrus's Fables are `process_phaedrus.py`,
De bello Gallico is `process_de_bello_gallico.py`,
Catullus's Carmina are `process_catullus.py`,
and Amphitruo is `process_amphitruo.py`.

The ids are the same on every run, so that a run changes only the rows whose data changed:
the work's comes from its edition's URN (`urn:cts:latinLit:phi0975.phi001.perseus-lat2`),
which must be the edition's `n` when it has one,
its author's from the URN's textgroup (`urn:cts:latinLit:phi0975`), which the author's other works share,
and each subdivision's from the work's id and the type and count of each subdivision down to it
(`BOOK 0/POEM 3/VERS 12`).
So a subdivision's id follows its place, not its edition label:
a verse added or removed moves the ids of the later subdivisions of its type next to it, and of what they hold.
Another edition of a work is another work, with ids of its own.

## Overview

The script performs the following key functions:

-   **Parses** the TEI XML file of the work (`util/tei_edition.py`):
    its divisions, each with divisions of one kind or with text of its own, never both
    (the edition holds books, poems, chapters, sections, acts, letters or orations, or its own verses and speeches;
    a book, poems, chapters, sections, letters, or its own verses, line groups and paragraphs;
    a chapter, sections or paragraphs, and verses that its prose quotes;
    a poem, poems or its own verses and paragraphs;
    an act, scenes;
    a scene, speeches and its own verses, with its stage direction (`<stage>`) for its title;
    a letter, sections or its own verses, line groups and paragraphs;
    an oration (a `speech` of a collection, not a play's `<sp>`), sections;
    a section, paragraphs and verses that its prose quotes);
    line groups (`<lg>`, also nested) and speeches (`<sp>`, whose `<speaker>` is their title);
    verses, titles and paragraphs, each with the text of its quotations (`<q>`, `<said>`, `<quote>`, `<cit>`),
    words set in capitals (`<hi rend="uppercase">`, and `<emph>` with the same `rend`),
    words set in small capitals (`<hi rend="smallcaps">`, and `<emph>` with the same `rend`),
    words set in italics or in bold
    (`<hi rend="italic">`, `"italics"`, `"ital"` or `"bold"`, and `<emph>` with the same `rend`,
    and a `<q>`, a `<said>`, a `<quote>` or a `<foreign>` with `italic`, `italics` or `ital` in its `rend`),
    numerals (`<num>`, whose `rend` can have `overline` and `smallcaps`),
    numerals overlined or in a box (`<hi rend="overline">` or `"box"`, and `<emph>` with the same `rend`),
    regularized words that have no other spelling beside them (`<reg>` outside a `<choice>`),
    names and their parts (`<persName>`, `<placeName>`, `<name>`, `<forename>`, `<surname>`, `<addName>`, `<genName>`),
    unclear letters (`<unclear>`), words tagged as words (`<w>`), the titles of works (`<title>`) and dates (`<date>`),
    and without its blank spaces (`<space/>`), its labels of another numbering
    (a `<label>` whose type starts with `alt_` or whose place is the margin, which prints a milestone's numbering),
    its line breaks (a line break between words is a space)
    and the stage directions straight in the edition, before or between its speeches,
    where no division takes one for its title;
    additions, deletions,
    and, outside a `<choice>`, the edition's sic (`<sic>`) and the editor's corrections (`<corr>`),
    each with a supplementary `EDIT` row over its tokens (`addition`, `deletion`, `sic`, `correction`),
    and blocks marked for deletion as a whole;
    and lost passages (`<gap reason="lost">`, `"omitted"` and `"ellipsis"`, which is text left out too,
    so its supplementary entry says omitted) where they are in a block.
    A milestone of a section or a chapter (`<milestone unit="section" n="2"/>`)
    and a line break of Plautus's or Terence's old count by act and scene (`<lb ed="actscene" n="15"/>`)
    get a supplementary `MLST` row over the first token after them (`section 2`, `line 15`), a lost passage's too,
    or over the next block's first token where their own block has none after them.
    The walker raises on a milestone's unit or a line break's `ed` in none of its lists,
    on a section's, a chapter's or a line's milestone without an `n`,
    and on a section's or a chapter's inside a division of its own unit or inside a note,
    and the other units get no row: a card's, a page's or a print's, names, and second numberings.
    A unit or an `ed` outside the lists could be a lost section, chapter or line under a misspelling,
    so it raises, like an unknown word of a rend.
    In a division that holds sections, a paragraph of section `<seg>`s (`<seg type="section" n="1">`) is its sections,
    each with the seg's `n` and a paragraph of its text:
    Nepos's lives number their sections so, inside a paragraph for each chapter.
    Every paragraph of that division is then made of them,
    and the walker raises on text or any other element beside them.
    A speaker's label in a prose dialogue is the title of a speech,
    whose paragraph holds the words after it, up to the next label or the paragraph's end:
    a `<label type="speaker">` straight in a paragraph or in a `<quote>` without a rend straight in it,
    or a label first in a `<said>` straight in the paragraph that names its speaker in its `who`.
    Partitiones oratoriae, De re publica, the Academica and the Lucullus label their speakers the first way,
    and De senectute and De amicitia the second.
    A `<said>` with a `who` and no label first in it is the words of the last label's speaker,
    so it raises unless the last `<said>` with a `who` before it, in the edition's order and outside notes,
    has the same `who`: the `who` itself gets no row.
    The words before the first label, white space aside, are a paragraph of their own,
    so a division that holds paragraphs holds speeches too.
    The name in a label's `n` (`<label type="speaker" n="Cicero">C.</label>`) is kept
    to check the label's words with the work's expansions.
    A speaker's label anywhere else in a paragraph raises,
    since it would split the quotation, the block or the rendition that holds it,
    and so does one with no words after it.
    A lost passage straight in a division, or a verse without an `n` that is only one,
    ends the verse or the paragraph right before it,
    or starts the first part after it where no part stands before it and that part is a verse or a paragraph,
    and raises anywhere else.
    A verse or a line group straight in a paragraph,
    in a quotation inside it (`<q>`, `<said>` or `<quote>`) or in a line group
    is a row inside the paragraph's row, over its own tokens, which are the paragraph's too, in place,
    with no edition label and the paragraph's reference: a quoted verse counts no line of the work's.
    So is a paragraph straight in a quotation (`<q>`, `<said>` or `<quote>`) inside a paragraph,
    which can hold verses, line groups and quotations of paragraphs in its turn.
    Each holds the marks added to a quotation that begins or ends with it, white space aside,
    and the closing signs right after it (`.`, `!`, `?`, `:`, `,`, `;`, `)` or `]`):
    a book prints each mark with its verse, and the reader starts a line at each block's start.
    One that is only a lost passage is a verse of its own.
    Where one starts right after another one's end, notes aside, a space stands between the two:
    TEI gives the white space between two verses no meaning, so an edition can write none.
    Straight in a section or a chapter, a verse without an `n` and a line group of them
    are read beside the paragraphs, each verse with no edition label and the division's reference,
    and a quote there, or a citation (`<cit>`) in a section, is read through: its verses are the division's,
    and a quote with text of its own and no verse, line group or paragraph is a paragraph.
    A quote in Greek or in Punic there gets a `LANG` row across its parts, with its verses in its code-switch.
    A citation gets a `BIBL` row across the words of its quotes.
    A numbered verse there raises, since the work's configuration says whether the division is a poem,
    and so do a quote with text of its own beside its verses, a quote in Greek in Latin letters,
    a citation straight in a chapter,
    a paragraph, a lost passage, a note, a milestone or a line break straight in a quotation that it reads through,
    and a page break straight in such a citation.
    A quote that the edition indents, with `blockquote` or `align(blockquote)` in its rend,
    gets a supplementary `REND` row of `blockquote` over its tokens, lost passages included, across its parts too,
    and over the marks and signs that touch the blocks at its edges,
    so that it covers every token of the rows inside it.
    One that holds text and no block is a paragraph inside its paragraph too, so that it starts a line.
    An indented quote inside a verse or a title raises, and so does an empty one.
    The words of a quote's rend come from a closed list,
    since a word that the walker doesn't know could be a lost indent:
    `blockquote` and `align(blockquote)` for its indent, `italic`, `italics` and `ital` for its italics,
    and `smallcaps`, `spacing`, `single`, `double` and `merge` for nothing.
    A `<foreign>`'s rend comes from the same list, so one with `blockquote` is an indented quote in another language,
    and a `<q>`'s or a `<said>`'s from a list of its own:
    `single`, `double` and `merge` for its marks, the italics' three, and `smallcaps` and `spacing` for nothing.
    A word outside its list raises, with the list in the message.
    A verse's `rend` isn't read (`<l n="2" rend="indent">`), so its edition's indent gets no `REND` row,
    and the reader indents no verse but one quoted in prose.
    A verse, a line group or a paragraph inside a verse or a title raises,
    and so do an empty one inside a paragraph, a line group with text of its own there,
    a milestone, a line break, a page break or a blank space straight in a line group there,
    a verse or a line group in any other element of a paragraph's text, and a paragraph anywhere else in a paragraph.
    A digit raises in the text of a verse, of a paragraph or of a letter's title:
    no edition prints one there, so it can only be the edition's mistake.
    Any other title can have a digit, but one inside a Greek element raises, since it can only be the edition's mistake.
    Outside a code-switch, a hyphen right after a letter in a paragraph's own text raises too,
    and in a verse's own text one with a letter after it, white space aside,
    each block inside a paragraph by its own rule:
    the hyphen of a printed line that cuts a word in two.
    A verse's last hyphen is read, since a poet can divide a word between two verses ("Assigns Expansions", below).
    A combining mark outside a code-switch raises in any verse, title or paragraph, since no rule reads one yet,
    but for an overline typed after a letter inside a `<num>`:
    that letter is overlined, and the overline leaves the text.
    Two bars typed around all of a `<num>`'s letters put them in a box, and leave the text too,
    with the overlines that make the box's top (`|ⅽ̅ⅹ̅|`).
    A bar that touches an overline outside a `<num>` raises, on its left or on its right,
    through a note, a page break or a milestone too (`|<hi rend="overline">XIII</hi>|`),
    since no rule reads one there yet.
    Inside a `<num>`, Unicode's Roman numeral characters are their letters (`ⅹ` is `x`),
    and one outside a `<num>` raises, since no rule reads one there.
    A closing sign (`.`, `!`, `?`, `:`, `,`, `;`, `)` or `]`) straight before a letter raises in the text of any block,
    through a note, a page break or a milestone too (`mihi?crede`):
    most often a space that the edition misses, and otherwise a sign inside a word that no rule reads yet.
    Two elements of one rendition that touch inside a word raise in any block, through a page break or a note too
    (`<hi rend="italics">ad</hi><hi rend="italics">Capuam</hi>`):
    the edition's mistake, fixed by one element or by a space between the two.
    So do two elements in capitals, or two in small capitals, though neither gets a mask.
    A page break (`<pb>`) is left out wherever a division or a block can hold one,
    so that a page that starts inside a word doesn't split it,
    and so is the edition's title page, which its header gives:
    each heading and author's name (`<docAuthor>`) before the edition's first part.
    A line break between the parts of the edition or of a division, outside the old count by act and scene,
    is left out too,
    and so is a commentary beside the edition (`<div type="commentary">`), which isn't the work's.
    So are Seneca's five stage directions (`<stage>Andromacha Senex Astyanax</stage>`),
    each at the head of a scene that is no division of its edition:
    a title needs a division, and a scene's division needs an `n`, which the edition doesn't give there.
    Each speech names its speaker anyway.
    The walker raises on a note, a milestone, a line break or a page break straight in an act or an oration,
    which hold a heading and their divisions alone.
    A printed volume straight in the edition (`<div subtype="part">`) is nothing of the work's,
    and its divisions are read as the edition's: the edition cites them straight through it.
    An abbreviation with its expansion, `<choice><abbr>locutu's</abbr><expan>locutu<ex>s e</ex>s</expan></choice>`,
    is read as printed, and the edition's expansion is kept to check the work's own;
    so is the shape of Amphitruo, Curculio and Menaechmi, with the `<expan>` inside the `<abbr>`,
    until their editions are fixed.
    A word with a regularized spelling beside it, `<choice><reg>aer</reg><orig>aër</orig></choice>`,
    is read as printed too,
    and gets a supplementary `EDIT` row over its tokens with the other spelling (`regularization aer`).
    A misprint with its correction beside it, `<choice><sic>Exempium</sic> <corr>exemplum</corr></choice>`,
    is read as corrected,
    and gets a supplementary `EDIT` row over its tokens with the printed spelling (`misprint Exempium`).
    A sentence can start with a small letter by either tag, and keeps it:
    `<reg>etsi</reg> vereor, iudices` starts with etsi,
    and `<choice><sic>Nec</sic> <corr>nec</corr></choice> iam poterat` with nec, under the row `misprint Nec`.
    The edition has no capital beside such a `<reg>`,
    and a capital by code at these two tags alone would leave the corpus less consistent:
    by a rough count at canonical-latinLit `ec4cd4e`,
    76 prose editions start most of their sentences with a small letter, 42 of them without a single `<reg>`.
    A fix of the editions, with an `<orig>` for the capital, would touch 60,120 `<reg>`s in 52 editions.
    The reader can draw a sentence's capital from `sentenceIdx`, with no new data.
    A work's title in the text, `qui in <title>Oratore</title> tuo`, gets a supplementary `WORK` row over its tokens:
    the URN of the cited work's edition, from the work's `cited_edition_urns_by_idx_of_the_title_s_first_token`,
    or the title's words where it has `None`, for a work outside the corpus.
    A title without its entry fails the work, before any call to the macronizer,
    and so does an entry for a token that starts no title.
    A date with a `when` outside a code-switch,
    `<date when="-0065">L. Iulio Caesare, C. Marcio Figulo consulibus</date>`,
    gets a supplementary `DATE` row over its tokens, with the `when` character for character.
    Every `<date>` outside a code-switch, with a `when` or without one,
    also keeps its place in the text for "Reads Roman Days", below,
    where it settles a lone form of the Nones, and stops the work if it contradicts its day.
    A quotation with its source, `<cit><bibl>Diom. GL I, p. 365 Keil</bibl> <quote>Nullum est…</quote></cit>`,
    is read as its quotations, and gets a supplementary `BIBL` row with its `<bibl>`'s text over their words,
    with a lost passage between two of them and none at either end.
    An empty `<bibl>` with the source in its `n` gets one over the token after it,
    or over the one before it at its block's end,
    and one straight in a chapter gives no row.
    A `<bibl>` with text outside a `<cit>` raises, since nothing ties its source to its words.
    A correction whose first or last letter touches a letter outside its `<choice>` raises,
    through a note, a page break or a milestone too
    (`<choice><sic>[rem</sic> <corr>rem</corr></choice>intermissam`): it can only be the edition's mistake.
    A correction that only takes a square bracket out of its misprint raises, unless a deletion holds it:
    the bracket is the print's sign of a deletion, and the edition has no `<del>` for it.
    A `<choice>` whose `<sic>` and `<corr>` hold the same text raises, inside a deletion or not:
    a correction that changes nothing can only be the edition's mistake.
    A division's headings in a row, before its first part, are its one title, with a space between each two,
    and a Greek heading is a code-switch in the title.
    An element in Greek (`xml:lang="grc"` or `greek`) or in Punic in Latin letters (`latpunic`) is a code-switch,
    with everything inside it, verses and quotations too, unless it's inside one already.
    A `<foreign>` is read only in one of these languages.
    A division in Greek raises,
    and so does an element in a different language inside a code-switch, Latin too, unless it's in a note:
    no edition has either.
    Greek typed in beta code, a Latin letter for each Greek one and a sign for each of its marks (`e)mfatikw/teron`),
    is converted to Greek script (`ἐμφατικώτερον`) one whole element at a time, in a note too:
    beta code is an edition's mistake, which code converts since its scope is tiny.
    Greek in both scripts in one element raises,
    and so does beta code with a character outside the rules of its table.
    So does a Greek letter outside a Greek element, which can only be the edition's mistake,
    and so does a code-switch whose first or last letter touches a letter outside it, notes aside:
    most often a space that the edition misses, and otherwise a word across the element's edge,
    which no rule reads yet.
    An element in any other language than Latin, Greek or Punic raises, unless it's a note or a heading.
    A heading in English or another language that isn't read is a supplementary note over what holds it,
    and takes no tokens.
    So is a note, unless it has a lemma (`<lem>`, `<w type="lemma">`) that matches the last words before it,
    without punctuation or case, with two dots or more, spaced or not (`...`, `. .`), for the words between:
    then it's a note over those words.
    A lemma that matches nothing is logged as a warning that names the work,
    for whoever processes it to fix in the source.
    An empty note raises, with a target or without one: the edition fills it or leaves it out.
    A letter's opener (`<label rend="opener">`) holds its greeting (`<seg rend="salute">`), its title like a heading,
    and its dateline (`<seg rend="dateline">`), where and when the editor dates the letter:
    a supplementary note over the letter, with nothing for a lost passage in it,
    and a `DATE` row over the letter for the `when` of each date in it.
    Each of the three goes by its `rend` or its `type`, and an opener by its `n` too:
    Cicero's Ad familiares has `<label type="opener">`, `<seg type="salute">` and `<seg type="dateline">`.
    An opener inside a paragraph is the paragraph's text, with its greeting,
    and one elsewhere raises, and so does a dateline inside a paragraph.
    Any other label raises too, but a speaker's in a paragraph,
    and the error for one without a type names the edition's fix: a type, or the element that it stands for.
    A note with more than one lemma raises, and so does one with a lemma outside a verse, title or paragraph.
    A note that stands outside any verse, title or paragraph, that its `n`, `type` or `place` calls marginal,
    that holds a verse or a paragraph, or that stands between two letters, which are then read as one word,
    has to be in the work's `notes_checked_against_the_page`, with its reference and its text,
    once someone has read it against the printed page:
    editions have written headings, verses of the text and the page's line numbers as such notes,
    and code can't tell them from a note, nor a word that runs through a note from a space missing in the edition.
    A note of several of those shapes is listed once, and the work's error names each.
    The work fails on one that isn't listed, and on one that is listed and that the edition doesn't have;
    the same note twice is listed twice.
    A poem whose `n` the work configures, such as `prologus`, gets that type.
    In every edition a satire is a poem, and a prologue or a preface a prologue (`PROL`):
    other names for a poem, cited by their own subtype.
    A division whose subtype the work configures
    (`division_types_by_subtype_used_for_another_kind`) is read as one of the type given,
    where the edition uses that subtype for another kind of division than the dataset does:
    Ausonius's Parentalia has each of its poems in a `section`,
    so with `{'section': 'POEM'}` its sections are poems, which hold verses and are prologues where their `n` says so.
    Only the subtypes that are read can be configured (book, poem, chapter, section, act, scene, letter, speech).
    Any other structure raises, rather than being guessed at,
    and so do typography of any other `rend`, an overline or a box around anything but a numeral's letters,
    and a `<num>` with another word in its `rend`, since each can change the text's meaning:
    an overline multiplies a numeral by a thousand, and a box by a hundred thousand.
-   **Segments** the text into individual tokens (words, punctuation, etc.)
    and normalizes digraphs (`æ` → `ae`, `œ` → `oe`)
    and takes out the acutes that mark the ictus (`audácior` → `audacior`, kept in `ictusBitMask`)
    to maintain skeleton identity with macronized forms.
    Each character that the edition prints in italics, in bold, overlined or in a box,
    punctuation and a quotation's marks included,
    has its bit in its token's `italicBitMask`, `boldBitMask`, `overlineBitMask` or `boxBitMask`
    (`PIPELINE_CONTRACT.md`, section 1).
    A rendition that starts or ends inside a token gives its bit to the characters under it alone:
    `ne<emph rend="italic">pos ei</emph>us` is the italic `pos` of nepos and the italic `ei` of eius.
    None of Latin's rules applies in a code-switch (`PIPELINE_CONTRACT.md`, section 4):
    a word there is a run of letters that keeps their combining marks, Greek's elision sign `᾽`
    and any hyphen between two of them (`παρ᾽`, `ych-ibarcu`),
    and it keeps its digraphs, its acutes and its letters, whatever the configuration's spellings;
    any other character but white space is a sign of its own.
    A printed word listed in the work's `WorkConfiguration.spellings_beyond_the_letter_convention_by_printed_word`
    is replaced by the spelling it maps to, in tokens and titles, before Morpheus and the macronizer see it
    (with `'Mercvrivs': 'Mercurius'` in it, `Mercvrivs` → `Mercurius`).
    Each quotation mark and apostrophe is a token too,
    which gets its character once the whole text is segmented (`util/quotation_marks.py`).
    A quotation that the edition tags (`<q>`, or a `<said>` that names no speaker, like Nepos's three)
    gets marks before the first element of its chain and after the last:
    an element whose rend has `merge` goes on with the last chain in the chain that holds it.
    Their pair is the one whose openings the edition prints most,
    a straight mark counting half and a chain's rend (`single`, `double`) one, or “ ” with no evidence;
    a quotation inside another, or inside printed “ ”, gets the other pair.
    Printed marks become typographic, a straight " “ or ” and a straight ' ‘ or ’, and every apostrophe '.
    In a code-switch a ’ or a ' is always an apostrophe, whatever the characters around it.
    Where the characters around a printed straight mark or ’ don't say whether it opens, closes or is an apostrophe
    (a ’ after a letter can be either), the work's `unsettled_printed_marks` says,
    and where code can't follow the printed marks before a tagged quotation
    (a ‘, a straight mark, a ’ after no letter, in its textpart,
    the innermost book, poem, chapter, section, act, scene, letter or oration that holds it,
    or the edition when none does: a line group or a speech of a play isn't one),
    `quotations_inside_printed_marks_by_idx_of_the_opening_mark` says whether the quotation is inside one;
    the work fails without an answer and with one that nothing reads.
    It fails on a ” that closes no “ and on a “ still open where the edition ends, which can only be its mistakes,
    and on a «, », „ or backtick, which no edition of the corpus prints as a quotation mark.
    A tie between the two pairs, where a quotation takes the work's pair, isn't read yet.
    `<quote>` gets no marks: it isn't always a quotation in marks.
    Nor does a `<said>` that names its speaker, whose words are the speaker's own and not a quotation.
-   **Classifies Tokens**: Each token is assigned a `tokenType`
    (1 = word, 2 = abbreviation, 3 = roman numeral, 4 = punctuation, 5 = editorial marker, 6 = other).
    A word in a code-switch is of type 6, whatever its letters,
    and so is the rest of a word divided between two verses.
    A known spelling before a period is an abbreviation unless the rules below make it a word or a numeral.
    The period is a separate token.
    Known abbreviations include praenomina like `C.`, `M.` and `CN.`,
    offices and greeting words like `tr.`, `pl.`, `IMP.`, `COS.` and `DIC.`,
    the speakers of a dialogue like `ATT.`, `SC.` and `VA.`,
    and the words of a date like `a.`, `d.`, `Kal.`, `prid.` and `Apr.`.
    `L.` is the abbreviation `L` and a period.
    Each is known in its own case alone: `TR.` is an abbreviation, and `Tr.` a word and a period.
    Manius's is the token `M'` whichever apostrophe the edition prints (`M’.`),
    and its row's name has the straight one too.
    A known abbreviation that is also a whole word before a period
    (`Id.` and `id.`, the pronoun, and `Non.` and `non.`, the adverb)
    takes its class by hand, from the work's `is_an_abbreviation_by_idx_of_the_token_that_could_be_a_word`:
    `True` for an abbreviation, which needs its expansion,
    and `False` for a word, which is then read like any other word, its period at the end of its sentence.
    No other value is a class there.
    The work fails, before the macronizer is asked, when one of them has no class there,
    and when a class is there for any other token.
    The numerals come from [`whothefluff/latin-numerals`](https://github.com/whothefluff/latin-numerals),
    pinned by commit in `requirements.txt`,
    which recognizes each token by its spelling and by the edition's marks of a numeral:
    a `<num>`, an overline, a box, and a place alone in a heading, signs aside (`<head>VI.</head>`).
    A speaker's label is no such heading, since a letter alone is an initial there.
    A numeral that no Latin word spells is a numeral (`XII`, `IIX`), whatever Morpheus answers for it,
    and so is any numeral that the edition marks (`<num>vi</num>`, `<hi rend="overline">vi</hi>`).
    A `<num>` is one numeral, and so one token across its printed groups and its signs,
    with one space for the white space between two of them:
    `<num>ciↄ ciↄ ciↄ</num>` is the token `ciↄ ciↄ ciↄ`, and `<num>∞cc</num>` the token `∞cc`.
    Two `<num>`s side by side are two numerals.
    A `<num>` that states a value, in its `n` or in its `value`, has to state the value of its letters,
    which latin-numerals gives from them with their overline and their box,
    with commas between its digits or without them (`n="16,000"` for `x̅v̅i̅`, `value="0120"` for `CXX`).
    The work stops at any other: `n="260,000"` for `ccvi` under an overline, which is 206,000, and `n="unclear"`.
    A token that could be a numeral or a word
    (`vi`, `mi`, a letter alone such as `C`, and an `S` right after a numeral, its half)
    takes its class by hand, from the work's `is_a_numeral_by_idx_of_the_token_that_could_be_a_word`
    (`IS_A_NUMERAL_BY_IDX_OF_THE_TOKEN_THAT_COULD_BE_A_WORD` in Phaedrus's script):
    `True` for a numeral, and `False` for a word, which is then read like any other word.
    No other value is a class there (`None`, `0`, `'False'`).
    The work fails, before the macronizer is asked, when one of them has no class there,
    and when a class is there for any other token.
    The work stops at an unrecognized numeral:
    a token of a numeral's characters that spells neither a numeral nor a Latin word (`vll`),
    and one that the edition marks as a numeral and that spells none (`<num>vix</num>`),
    a numeral printed against a word among them (`IIIIstadium` under an overline), which needs a space in its edition.
    The edition's marks of a numeral come first, then the known abbreviations, then latin-numerals.
    `<num>C</num>.` is a hundred and a period, and the `S.` after `XII` is an abbreviation.
    Six known abbreviations spell a numeral too, `C.`, `D.`, `L.`, `M.`, `V.` and `d.`,
    so each takes its kind from its expansion:
    a numeral where the expansion is a form of its value's words (`V.` for `quīntum`),
    and otherwise an abbreviation, whose expansion has to start with a stem of its words
    (`Vībium`, and `diem` for `d.`).
    No stem of theirs starts a word of their value, so no expansion is both.
    A `<num>` at the start of a word (`<num>x</num>viri`) leaves it a word, printed short ("Assigns Expansions", below),
    and raises when its letters spell no numeral (`<num>ivx</num>viri`);
    one that holds any other part of a token (`HS<num>x</num>`) raises too.
    An overline or a box on a word in a code-switch raises, since only a numeral takes one.
-   **Determines Proper Noun State**: For each word, it queries a local Morpheus API
    to determine if the word is a common noun (0), a proper noun (1), or could be either (2),
    based on both its dictionary form and its context in the text.
    Morpheus never sees a word in a code-switch, which has no state.
    The queries come after the configuration's checks,
    except the checks of the Roman days and of the words printed short.
    A problem in an earlier check fails the work with no query.
    An abbreviation gets the state of its expansion, which is written by hand:
    1 where it starts with a capital (`S.` for Spurius) and 0 where it starts with a small letter (`S.` for salutem),
    and none before the expansion is written, when the work's one error is the missing expansion.
    An abbreviation's period leaves the word after it in the context that the abbreviation leaves it:
    `Pisone` after `tr.` is a capital inside a sentence, and after `L.` one after a capital.
    A numeral's period that ends no sentence ("Computes Sentence and Word Indices", below) does the same:
    `Pisoni` after `xii.` is a capital inside a sentence, and after `XII.` one after a capital.
    Numerals are forced to state 0.
    The work's `proper_noun_overrides` set a token's state by hand,
    each with the token's idx and its word in the edition's letters:
    `iam` where `work_contents.csv` has `jam` ("Spells Consonants as `j` and `v`", below).
    Another word at that idx is a problem of the configuration:
    a word added to the edition, or taken out of it, moves the idx of every token after it.
-   **Detects Enclitics**: During morphological analysis, the script detects fused enclitics
    (`-que`, `-ne`, `-ve`, `-ue`, `-dum`) by comparing Morpheus's returned surface forms against the full token.
    When the full token is absent from the surface forms but a stem + clitic decomposition matches,
    the enclitic is recorded.
    Morpheus is queried with strictCase,
    and a capitalized token gets no analysis when all its forms are lowercase (`Seque`),
    so the token is looked up in both.
    An enclitic counts only when neither answer analyzes the whole token: `Iove` is Juppiter, not `io` and `ve`.
    When one case is split and the other has no analysis, the other case's host is still looked up,
    since a capitalized host can be a name.
    When neither case has any analysis, the host is looked up in both.
    For `-dum`, an additional check restricts detection to stems that are imperatives, interjections, or adverbs.
    Which endings are split, and why: [`ENCLITICS.md`](../../../ENCLITICS.md).
-   **Assigns Expansions**: Abbreviations and numerals can be given a macronized expansion
    (e.g., `C` → `Gāius`, `I` → `ūnum`)
    via the work's `expansions` (`WORK_SPECIFIC_EXPANSIONS` in Phaedrus's script), keyed by fragment index.
    These expansions are always macronized because they feed directly into the app's macron-aware normalization columns.
    A word printed short gets its whole word there too, keeps a word's proper noun state, and gets no enclitic.
    Plautus and some other poets join es ("you are") to the word before it, and leave letters out:
    `locutu's` is locutus es.
    Such a contraction is three tokens, the words locutu (`locūtus`) and s (`es`) and the apostrophe,
    so that each is looked up and counted as its whole word.
    The work fails, before the macronizer is asked, when one of the two words lacks its expansion;
    when the edition expands them (locutus es) and their expansions, joined by a space,
    don't have its letters without macrons and case (where the edition prints one letter for two, either);
    when it doesn't (Catullus's `beatu's`),
    and the first one's expansion doesn't start with the letters that it prints, or the s's isn't es;
    and when any other word has an expansion.
    An entry for a token that is no Latin word, abbreviation or numeral, or for an idx past the last token,
    fails the work at the same point.
    The work fails too when the words that the edition expands,
    each with its expansion or a word without one as printed, have other letters than the edition's,
    and so does a speaker's label whose words have other letters than the name in its `n`:
    Partitiones oratoriae's `C.` takes `Cicerō`, and its `Pater.` takes none, since it prints the whole name.
    An abbreviation's expansion starts with a stem of one of its words, macrons and case aside,
    or the work fails, before the macronizer is asked:
    each word of the lists in `util/abbreviations.py` has its stem beside it, written by hand.
    `L.` takes `Lūciō`, and the work fails at `Mārcō`.
    The stem guards the word and not its form, so `Lūcium` passes for `Lūciō` too.
    A word that starts with a tagged numeral is printed short too:
    `<num>c</num>virali` is the word cvirali, and its expansion is its whole word (`centumvirālī`).
    The work fails when such a word lacks its expansion,
    when the expansion doesn't end with the letters after the numeral (virali),
    and when a cardinal of the numeral doesn't stand before them, in small letters
    (`centum`, and `duum` in `duumvirīs`).
    A word that a poet divides between two verses is printed short too,
    such as Catullus's `ulti-` at the end of 11.11 and `mosque` at the start of 11.12:
    the word ulti has the whole word for its expansion (`ultimōsque`),
    and mosque, a token of type 6, has none, so that the word is looked up and counted once.
    The work fails when a verse ends in a letter and a hyphen and the word before the hyphen lacks its expansion,
    and when the expansion has other letters than the word's two parts together.
    The expansion is by hand since some editions type a dash as a hyphen,
    and no rule tells the two apart:
    Silvae 2.7.62 ends in `Pollae-`, and the next verse starts at `iocunda`.
    A numeral's expansion is a form of the words of its value,
    both by [`whothefluff/latin-numerals`](https://github.com/whothefluff/latin-numerals):
    the value comes from the numeral's letters with its overline and its box,
    and the words are that number's cardinal, ordinal, distributive and adverb,
    in each case, gender and variant, with their macrons and one space between two words.
    `XIII` takes `tredecim`, `tertiam decimam` and `ter deciēs`, and `xx` under an overline `vīgintī mīlia`.
    Which of them an occurrence is stays the hand's: the script checks the expansion, and never picks or writes one.
    The work fails, before the macronizer is asked, when a numeral's expansion is no such form in small letters,
    a word without its macrons among them (`viginti milia`).
    A word that the hand classes gets no such check, and a numeral that it classes always does.
    The work stops at a numeral with the S of a semis, a half (the `S` of `III S`, and `IIS`),
    which has no value there, with or without an expansion: no check of a semis's expansion is built yet.
    It stops too at a numeral with an expansion whose value has no words there:
    from a million on, any number but the counts of hundred thousands within its rules (1,234,000).
-   **Computes Sentence and Word Indices**: A `sentenceIdx` (per work)
    increments on sentence-terminal punctuation (`.`, `!`, `?`) and at forced boundaries:
    a title, the block after it, whether or not the title ends with a period,
    the first block of a poem, prologue, epilogue, letter or oration,
    and the word after an opener inside a paragraph, whether or not the opener ends with a period.
    An abbreviation's period ends no sentence,
    so a sentence that ends with an abbreviation runs into the next one:
    Ad Brutum's `ANTONIVS PROCOS. Magna admiratio` (2.5.3) is one sentence.
    Whether a numeral's period ends its sentence is the hand's,
    from the work's `period_ends_the_sentence_by_idx_of_the_numeral_before_it`, keyed by the numeral's idx:
    `True` for a period at the sentence's end, and `False` for one inside the sentence
    (`Legionis VIIII. et X. milites`).
    No other value is a class there.
    The work fails, before the macronizer is asked, when a numeral before a period has no class there,
    and when a class is there for any other token.
    A `wordIdx` (per sentence) increments only for tokens with `tokenType` ≤ 3,
    and is `NULL` for punctuation, editorial markers, and other non-word tokens.
-   **Generates Source References**: Each token receives a CTS-style `sourceReference` string
    for display in the reader and concordance results:
    the TEI `n` of each division above it that the edition cites
    (the work's `cited_division_subtypes`, which names them by their TEI subtype, whatever type it gets),
    then its verse's (e.g., `3.7.12` for book 3, poem 7, line 12 in Phaedrus,
    and `14a.3` for poem 14a, line 3 in Catullus, who cites poems but not books).
    A speaker has the reference of the first verse or paragraph of its speech.
    A heading above which no division is cited has that of the first verse or paragraph of its division:
    Prudentius's Praefatio is cited by line alone, so the heading of its one book is at `1`, with its first verse.
-   **Reads Roman Days**: Each Roman day of the text gets a row in `work_content_roman_days.csv`
    (`PIPELINE_CONTRACT.md`, "Roman Days"), by `util/roman_days.py`, whether a `<date>` tags it or not.
    A day is the Kalends, the Nones or the Ides, in a whole word (`Kalendis`, `idus`),
    in the host of an enclitic that Morpheus splits off (`Idusque`), over the whole token,
    or in an abbreviation whose expansion is one of their forms (`Kal.` for `Kalendās`),
    with the words before it and after it in its sentence that belong to it:
    its counts, after ante diem, after diem alone (Ammianus's `diem octavum iduum Novembrium`) or after neither,
    or postrīdiē or `posterum diem`,
    and its month, right before it or after it.
    A few words can stand inside the day, before its month (`Idus quoque Martiae`, `Nonarum illarum Decembrium`)
    and between diem's counts, prīdiē or postrīdiē and the day word (`pridie autem Kalendas Ianuarias`):
    `vero`, `autem`, `quoque`, `tum`, `iam`, `usque`, `mensis`, `redeunt`,
    and the feminine plurals of ille, ipse and idem.
    `circiter` or `circa` can stand after any count.
    A count is a numeral or an ordinal from 2 to 19, its longest form first (`decimum et tertium` is 13), or prīdiē, 2.
    Without diem an ordinal is a count from 3 to 19 in -um, -ō or -a (`quinto Kal. Sextil.`, `tertia Nonis`),
    the genitive plural's -ārum and -ōrum aside (`Nonarum Aprilium` is the Nones).
    Counts joined by et share their reference (`ante diem quartum et tertium et pridie idus Novembres`,
    `III. et pridie kalendas Ianuarias`).
    A month inside the day's phrase is a feminine plural of its adjective, the contracted `Mais` and `Iunis` among them,
    or an abbreviation whose expansion is one.
    A festival after a count or postrīdiē is a reference too:
    the Terminalia, the Quinquatrus and the Parilia with their fixed days,
    and the Compitalia and the ludi Apollinares with none.
    A day's words run across blocks inside one sentence:
    `pr.` at the end of a paragraph and `non. Apr.` at the start of the next.
    A `nonae`, `nonas`, `nonis` or `nonarum` with no count or month in its phrase could be the ordinal nonus
    in either case (`Nonis castris`, nine days of march).
    A `<date>` settles it as the Nones.
    Elsewhere the work's `is_a_day_by_idx_of_the_token_that_could_be_an_ordinal` gives
    `True` for the Nones and `False` for the ordinal.
    After that choice, each Kalends, Nones or Ides without a month in its words needs its month by hand,
    in the work's `idx_of_the_month_by_idx_of_the_day_s_first_token`:
    the idx of the month's token by the idx of the day's first token, or `None` where the text names no month.
    No word of the text opens this check, since a month that no rule reads can't open it:
    an edition's slip (`Idibus Maus`), an abbreviation without its period (`Kal. April, postero die`),
    a month of Commodus's (`XIII kal. Invictas`).
    A slip waits for the edition's fix, and never for a `None`.
    The month can stand anywhere in the text, inside the day's letter where the day stands in one:
    far from the day in its sentence (`Martiis caelebs quid agam kalendis`),
    in another day's words (`inter Kalendas et Idus Septembris`),
    or in a sentence before (`ultra Martias Idus proferretur. pridie autem easdem Idus`).
    It can be one of Commodus's months (`XIII kal. Invictas`, 20 January).
    The error never offers one, since each of those names is an ordinary word in most texts (`legiones Romanas`).
    It can be a singular too, with mensis there or implied (`Idibus Augusti mensis`, `Nonis Decembri`).
    For an abbreviation the idx is the abbreviation's own, before its period, and its expansion gives the month.
    The row still covers the day's own words alone, since the words between the two need not belong to the day.
    The work fails on a missing entry, with the months of the day's sentence in the error,
    on a link to any other word and on an entry for any other token.
    Five calendars give each day its results (`PIPELINE_CONTRACT.md`, "Roman Days").
    Where a day with its month has several results (`pridie Kal. Ianuarias`, 29 or 31 December),
    the work's `chosen_days_by_idx_of_the_first_token_of_a_phrase_with_several_results`, keyed by its first token's idx,
    holds one of them as text (`'12-29'`, and `'09-23 09-24'` for two days),
    or `None` where the context settles none.
    A count whose reference day stands before it (`a. d. vii Actium`, and a numeral alone such as `tibi iii`)
    takes the reference of the day that the work's
    `idx_of_the_day_whose_reference_it_takes_by_idx_of_the_count_s_first_token` gives its first token,
    in the calendars of that day's choice,
    from a day before it and inside its letter where it stands in one.
    The count inherits that day's month, including a month by hand.
    Neither a linked count nor a festival takes a month entry of its own.
    An unresolved class, month or calendar choice delays the checks that depend on that answer alone.
    Once the answer is present, a stale entry for the day or a link to an ordinal is an error.
    The day's checks run once the walk's own classes have their answers,
    so a numeral without its class inside a `<date>` is a problem of the configuration and no error of the edition.
    The work fails, before the macronizer is asked,
    when a day with several results, ante diem and its counts abbreviated with no reference day after them,
    or a lone form of the Nones without a `<date>` has no answer there,
    when an answer isn't one of the day's results, a day before the count or a boolean,
    and when one is there for any other token.
    It stops at a day that no calendar has (`a. d. xix Id. Mai.`),
    at a count right before a day that the day's words leave out (`a. d. I id. Mai.`),
    at diem's counts, a prīdiē or a postrīdiē before a day word or a month that no rule reads with them,
    in the accusative or the genitive and one or two tokens later, a punctuation mark among them
    (`a. d. iii AS Sept.`, `diem sextum: idus Octobres`), with a link or without one,
    at an abbreviation of a day's word whose expansion is none of its forms (`Kalendam` for `Kal.`),
    and at a `<date>` over a day that starts or ends inside a token, or that holds a word outside its day but `vesperi`:
    those can only be the edition's mistakes.
    Counts with `et` between them give a day each.
    With `vel` or `aut` between them, each of those days is an alternative (`nonum vel octavum Kalendas Iulias`).
    A second reference in the accusative or the genitive, after a conjunction or a punctuation mark,
    takes the count of the day before it (`postridie kalendas quoque ac nonas`, `quartum Kalendas vel Nonas vel Idus`),
    in a row of its own and with a month of its own.
    An ordinal or a numeral from 2 to 19 before `ante` is a count too, with a month or `diebus` between them or neither
    (`tertium ante Idus Octobris`, `sextus Februarias ante idus`, `VI diebus ante Maias idus`).
    Nineteen is the longest inclusive count in the five calendars.
    A longer interval can describe a duration (`spatium dierum fere xxx ante Kalendas Decembris`).
    Three kinds of count could belong to other words:
    an ordinal alone, the adverb of `consul tertium Idibus Martiis`;
    any count before `ante`, the same adverb in `consul tertium ante Idus Martias`;
    and one that a second reference takes, the Nones' alone in `inter pridie Nonas et Idus Martias`.
    So the work's `first_idxs_of_days_whose_count_is_checked_against_the_text` has to list the first token of each such
    day, once someone has read its count in the text.
    The work fails on one that isn't listed, and on an entry for any other token.
    No entry gives such a day its other reading, so a passage that needs it stops the work until a rule reads it.
    A numeral alone needs no entry, the usual way to write a day (`v id. Sept.`).
    A count without diem that another word parts from its day stays outside the day, with no stop,
    since it can count something else (`Gaio Caesare tertium consule idibus Iuniis`).
-   **Performs Macronization**: It queries a local Macronization API
    to determine the correct vowel lengths for every word in the text.
    It gets a line for each verse, title and paragraph, with the blocks inside a paragraph in its line,
    so that it gets each word once.
    Its lines leave out each code-switch, with its signs.
-   **Handles Ambiguity**: It intelligently separates macronization results into two categories:
    -   **Unambiguous Macronizations**: Words with stable vowel lengths are stored in a global, reusable CSV.
        For state-2 words (proper-or-common), both capitalized and lowercase forms are stored
        only when the macronizer knows both and they agree;
        when the capitalized form is unknown to the macronizer, only the lowercase form is stored.
    -   **Work-Specific Macronizations**: Words whose macronization is uncertain (nonzero uncertainty mask), unknown,
        context-dependent (different macrons depending on proper noun status), or morphologically unanalyzable
        are stored in a work-specific CSV.
        An uncertain word has the spelling that the macronizer ranks first, and nothing corrects it for one token.
        For example, the Titan's name has his adjective's spelling, `Promēthēus` and not `Promētheus`,
        in Phaedrus's appendix.4.14 and in Catullus's 64.294.
        The mask marks its second e, and both spellings have one headword, so its lemma's counts are right.
    -   **Certain Macronizations That Differ**: When the macronizer is certain of a word
        but macronizes it differently in different places, the word stays out of the global CSV,
        and every certain occurrence that the reader would look up under it
        gets its own macronization in the work-specific CSV, with mask 0.
        So does a certain occurrence that the reader would look up under another token's macronization,
        such as a capitalized I under a numeral I's.
    -   Non-word tokens (punctuation, abbreviations, numerals, etc.) are stored in the unambiguous table as-is.
        A numeral is stored with its printed letters, certain, whatever the macronizer answers for them.
        So is an abbreviation (`A`, where the macronizer guesses `Ā`), whose macrons are its expansion's alone.
        So is a sign in a code-switch, but a token of type 6 isn't stored at all, since it's no Latin word,
        but for the rest of a word divided between two verses ("Words Printed Short", below).
        The list of abbreviations is the producer's alone:
        an abbreviation's row is right with none in the macronizer, and nothing measures its gain from one.
    -   **Words Printed Short**: A word with an expansion gets its macronization in the work-specific CSV,
        certain (mask 0), and not from the macronizer, which reads only the letters that it prints:
        its expansion's macrons on those letters where they start or end the expansion,
        a capital aside (locūtu of locūtus, s of es).
        A word that starts with a tagged numeral has the numeral's letters as printed,
        and then its other letters with the macrons of the end of its expansion (`cvirālī` of `centumvirālī`).
        Where they don't, as Amphitruo's old spelling `vaniloquo's` for vāniloquus es,
        the work's `macronizations_of_words_printed_short` gives it,
        by fragment index and with the token's letters (`vāniloquo`).
        The work fails, before the macronizer is asked, when one is missing there,
        when one is there that the expansion already gives or for a token that isn't a word with an expansion,
        and when its letters aren't the token's.
        A word printed short gets its j and v as any word does, from Morpheus's reading of the letters that it prints;
        where Morpheus has none, the work's `spellings_beyond_the_letter_convention_by_printed_word` gives them,
        as `{'Iniuriu': 'Injuriu'}` does for Curculio's `Iniuriu's`, injūrius es.
        The rest of a word divided between two verses gets the macrons of the end of the word's expansion
        (`mōsque` of `ultimōsque`), on the letters that the edition prints.
-   **Spells Consonants as `j` and `v`**: Where the edition prints one letter for two sounds,
    as Phaedrus's edition prints `i` for both `i` and `j`,
    each word gets the letter that Morpheus's analyses of the word have, so `iam` becomes `jam`.
    When Morpheus splits off an enclitic, the analyses of the host decide.
    Letters that the edition tells apart, `u` and `v` in Phaedrus's, stay as printed.
    Words are respelled only when the CSVs are written,
    because the steps before look words up as the source prints them.
    `works.csv` records the letters that the edition prints (`PIPELINE_CONTRACT.md`, section 5).
-   **Generates CSVs**: It outputs a comprehensive set of structured data files
    ready for aggregation and use in the final application.
-   **Validates Output**: It writes the files to a temporary directory
    and runs a series of internal checks to ensure the result makes sense, then moves them to the output directory.
    When any check fails, it raises and leaves the output directory as it was.
    The checks include:
    -   Sequential index integrity for contents and supplementary data.
        Subdivisions are counted among their siblings of the same type, from 0 up,
        whatever the edition numbers them (Phaedrus 4.24 has no verse 4),
        and a subdivision has one title at most, numbered 0, as the reader's unique index requires.
    -   Subdivisions without a parent: all of one type, where a prologue or an epilogue counts as a poem or an act,
        so that one that lost its parent doesn't reach the reader.
    -   Edition labels: books, poems, prologues, epilogues, chapters, sections, acts, scenes, letters, orations
        and verses have one,
        but for a verse that prose quotes, inside a paragraph or straight in a section or a chapter, line groups aside,
        and other subdivisions none.
    -   Subdivision parent-child range containment.
    -   The edition's text against the CSVs, by the checks' own reading and not the walker's.
        The verses, paragraphs, titles and speakers of the body outside notes and letters' datelines
        are compared with their rows, one to one and in order,
        each verse or paragraph inside a paragraph after the paragraph,
        and the error names the first one with a difference.
        The checks join a division's headings in a row into one title by their own code,
        without the headings that become notes,
        and a letter's greeting is a title for them too,
        and so is a stage direction, but for one straight in the edition.
        A paragraph of section `<seg>`s is its sections' paragraphs for them too, each the text of its `<seg>`.
        A speaker's label splits its paragraph for them too:
        the words before the first label are a paragraph, unless they're white space,
        and each label is a title, with the words after it, up to the next label, a paragraph.
        A verse, a paragraph or a title is named after its text,
        without notes, expansions, regularized spellings, misprints beside their corrections,
        labels of another numbering and sources (`<bibl>`),
        with one space for each run of whitespace or line break between words and none around it,
        and with `[...]` where a passage is lost, so one that is only a lost passage is named `[...]`.
        A verse or a paragraph inside a paragraph
        has the marks added to a quotation and the closing signs that touch it,
        and a space after another one that it touches, by the checks' own code too,
        and an indented quote that holds no block is a paragraph for them too.
        They read a quote or a citation straight in a division through by their own code,
        each lost passage in the block where the walker puts it.
        A title is compared with the name of the division that it heads, which keeps the edition's spelling.
        Its own row's name is spelled like its tokens, and is compared with them:
        split the way that text splits into tokens, it's their words, in order,
        with the words under a `LANG` row split by a code-switch's rules.
        A verse's or a paragraph's name, split the same way with each `[...]` as one token,
        has as many tokens as its row, with each `[...]` at a lost passage's token.
        A tagged numeral's printed groups and signs are one token in both checks, like the token of its row.
        Every `<gap>` there is a lost passage, with its verse or paragraph and its gap entry,
        the innermost of those around it, which have to hold one another,
        and the checks place one straight in a division by their own code.
        The checks add the quotation marks and write the printed ones by their own code,
        from the configuration's same answers, so a mark lost, added, moved or of the wrong pair fails them.
        They take a ’ or a ' in a code-switch for an apostrophe, by their own code too,
        and convert beta code with the walker's own function, whose tests pin every such element of the corpus.
    -   Languages: no two `LANG` rows of a work share a token, since the reader gives each the language of its row.
    -   Proper noun states: its expansion's for every abbreviation with one, 0 for every numeral,
        none for punctuation, editorial marks and other tokens.
        Words without one, which Morpheus has no analysis for, are logged for review.
    -   Macronization coverage (every word token has its own macronization,
        or an unambiguous one under the key that the reader looks it up by, which depends on its proper noun state).
    -   Expansion completeness (every abbreviation/numeral token has a supplied expansion).
    -   Sentence and word index correctness (sequential per scope, `wordIdx` null iff `tokenType` ≥ 4).
    -   Letters checked against Morpheus.
        Every word must have Morpheus's letter where the edition prints one letter for two.
        The check also logs, for review,
        the words that Morpheus spells with both letters of a pair that the edition tells apart,
        and the words that keep the edition's letters because no analysis has the same letters.

    It may require small manual adjustments.

## Shapes in no edition

No edition of the corpus has any of these shapes, so the producer's answer to each has met no real edition yet.
The first edition with a shape settles its answer, with a rule or a test,
and the shape's row leaves the table with that commit.

| Shape                                                                                                                                                                                                                                                                 | The producer's answer today                                                                                                                                        | Count                                                           |
|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------|-----------------------------------------------------------------|
| A citation whose quotes hold no token, lost passages aside: `<cit><bibl>Char.</bibl><quote> <gap reason="lost"/> </quote></cit>`                                                                                                                                      | A bare `IndexError` that names no place in the edition                                                                                                             | None of the corpus's 154 citations outside notes (2026-12-11)   |
| A block or an indented quote inside a paragraph, of one word against the word before it: `<p>Ait<quote><l>que</l></quote> et levis.</p>`                                                                                                                              | A bare `IndexError` that names no place in the edition                                                                                                             | None outside notes (canonical-latinLit `ec4cd4e`)               |
| A block or an indented quote inside a paragraph, against the word after it: `<p>Ait: <quote><l>Roma est</l></quote>et levis.</p>`                                                                                                                                     | One token of both words, `estet`, inside the block's row, and no error from the checks                                                                             | None outside notes (canonical-latinLit `ec4cd4e`)               |
| A block or an indented quote inside a paragraph, of more than one word against the word before it: `<p>Ait<quote><l>que Roma</l></quote> et levis.</p>`                                                                                                               | A failed check: more tokens in the block's name than in its row                                                                                                    | None outside notes (canonical-latinLit `ec4cd4e`)               |
| A verse without an `n` that is only a lost passage, among the verses of a quote straight in a section: `<p>Ait:</p> <quote><l>Roma est</l> <l><gap reason="omitted"/></l> <l>levis iam</l></quote>`                                                                   | The lost passage of the verse before it, where inside a paragraph it's a verse of its own                                                                          | None (2026-12-05)                                               |
| Manius's abbreviation with white space alone inside it: `<p>Ait M ' . Curium et.</p>`                                                                                                                                                                                 | Two tokens, `M'` and a period, and a failed check: one more quotation mark or apostrophe in the edition's text than among the tokens                               | None outside notes (canonical-latinLit `ec4cd4e`)               |
| A `<q>` in a heading of the edition's title page, with a `<q rend="merge">` after it: `<head>Carmina <q>dicta</q></head>`, then `<l n="1"><q rend="merge">ave</q> et</l>`                                                                                             | A bare `IndexError` that names no place in the edition                                                                                                             | None of the corpus's 96 headings in a title page (2026-11-14)   |
| A printed volume with no `n` and text of its own: `<div type="textpart" subtype="part">Titus Livius<div type="textpart" subtype="book" n="1"><p>facturusne</p></div></div>`                                                                                           | An error on its text that names the volume `part None`                                                                                                             | None of the corpus's 5 printed volumes, all Livy's (2026-11-27) |
| A misprint with an empty correction beside it: `<choice><sic>fruit</sic><corr/></choice>`                                                                                                                                                                             | No token and no supplementary row, and no error from the checks                                                                                                    | None (canonical-latinLit `ec4cd4e`)                             |
| A blank space between two letters: `tu<space/>am`                                                                                                                                                                                                                     | One token, `tuam`, and no error from the checks                                                                                                                    | None (canonical-latinLit `ec4cd4e`)                             |
| Greek's elision sign typed right after its Greek element: `Roma <foreign xml:lang="grc">παρ</foreign>᾽que est`                                                                                                                                                        | A sign of its own, outside the code-switch, and a failed check: more tokens in the block's row than in its name                                                    | None (2026-12-11)                                               |
| An `<expan>` over no word, abbreviation or numeral: `<choice><abbr>&amp;</abbr><expan>et</expan></choice>`                                                                                                                                                            | One token, `&`, and no check of the `<expan>`, with no error                                                                                                       | None (2026-11-11)                                               |
| Greek inside the misprint of a `<choice>`, inside a Punic code-switch: `<foreign xml:lang="latpunic">chon <choice><sic><foreign xml:lang="grc">υς</foreign></sic><corr>ys</corr></choice></foreign>`                                                                  | An error for an element in a different language inside a code-switch, outside a note                                                                               | None (2026-11-29)                                               |
| A milestone of a section, a chapter or a line of the old count after the edition's last token: `<p>Vale.</p> <milestone unit="section" n="3"/>` at the end of the body                                                                                                | No `MLST` row, and no error from the checks                                                                                                                        | None (canonical-latinLit `ec4cd4e`)                             |
| A milestone of a section or a chapter inside a numeral: `<num>X<milestone unit="section" n="9"/>V</num>`                                                                                                                                                              | No `MLST` row, and no error from the checks                                                                                                                        | None (canonical-latinLit `ec4cd4e`)                             |
| A milestone of a section, a chapter or a line of the old count inside a `<choice>`'s other reading, a misprint or a regularization: `<choice><sic>le<milestone unit="section" n="9"/>wis</sic><corr>levis</corr></choice>`                                            | No `MLST` row, and no error from the checks                                                                                                                        | None (canonical-latinLit `ec4cd4e`)                             |
| A milestone of a section, a chapter or a line of the old count inside an abbreviation's expansion: `<choice><abbr>Cn.</abbr><expan>Gna<milestone unit="section" n="9"/>eus</expan></choice>`                                                                          | No `MLST` row, and no error from the checks                                                                                                                        | None (canonical-latinLit `ec4cd4e`)                             |
| A milestone of a section, a chapter or a line of the old count inside a source's `<bibl>`: `<cit><quote>Roma est</quote> <bibl>Ov. <milestone unit="section" n="9"/>3</bibl></cit>`                                                                                   | No `MLST` row, and no error from the checks                                                                                                                        | None (canonical-latinLit `ec4cd4e`)                             |
| A milestone of a section, a chapter or a line of the old count inside a heading of the title page: `<head>Carmen <milestone unit="section" n="9"/>Fictoris</head>` before the first division                                                                          | No `MLST` row, and no error from the checks                                                                                                                        | None (canonical-latinLit `ec4cd4e`)                             |
| A milestone of a section, a chapter or a line of the old count inside a heading in another language: `<head xml:lang="eng">The <milestone unit="section" n="9"/>first</head>`                                                                                         | No `MLST` row, and no error from the checks                                                                                                                        | None (canonical-latinLit `ec4cd4e`)                             |
| A milestone of a section or a chapter inside a word: `<p>le<milestone unit="section" n="9"/>vis est</p>`                                                                                                                                                              | An `MLST` row over the next word, `est`, and no error from the checks                                                                                              | None (canonical-latinLit `ec4cd4e`)                             |
| A milestone of a section, a chapter or a line of the old count after a division whose last part is a division: `<div type="textpart" subtype="book" n="1"><div type="textpart" subtype="chapter" n="1"><p>Roma est.</p></div><milestone unit="section" n="2"/></div>` | A bare `AttributeError` that names no place in the edition                                                                                                         | None (canonical-latinLit `ec4cd4e`)                             |
| A line break of the old count inside a note: `<note>cf. <lb ed="actscene" n="5"/>Ov.</note>`                                                                                                                                                                          | No `MLST` row, and no error from the checks                                                                                                                        | None (canonical-latinLit `ec4cd4e`)                             |
| A lost passage with a description inside it: `<gap reason="lost"><desc>Desunt non pauca.</desc></gap>`                                                                                                                                                                | A `GAP` row with no word of the description, and no error from the checks                                                                                          | None outside notes (canonical-latinLit `ec4cd4e`)               |
| A lost passage in a title: `<head>Carmen <gap reason="lost"/> primum</head>`                                                                                                                                                                                          | A `GAP` row in the title's range, and two failed checks: no verse or paragraph around the lost passage, and a `[...]` in the title's name for a token with no word | None (2026-11-14)                                               |
| A lost passage in a heading in another language: `<head xml:lang="eng">The <gap reason="lost"/> first</head>`                                                                                                                                                         | A `NOTE` of the heading with nothing for the lost passage, and a failed check: one more `<gap>` in the edition than lost passages among the tokens                 | None (2026-11-14)                                               |
| A word whose tagged start spells no numeral: `<num>ivx</num>viri`                                                                                                                                                                                                     | An error that names the `<num>`'s letters and the word                                                                                                             | None (canonical-latinLit `ec4cd4e`)                             |
| A numeral with an expansion and a value without words in latin-numerals: `<num rend="overline">mccxxxiv</num>`, 1,234,000                                                                                                                                             | An error that names the numeral, its value and its expansion                                                                                                       | None (canonical-latinLit `ec4cd4e`)                             |
| A value stated on a word's tagged start: `<num n="12">x</num>viri`                                                                                                                                                                                                    | An error when the letters are worth another value, which names the `<num>`'s letters and the word                                                                  | None (canonical-latinLit `ec4cd4e`)                             |
| A `<num>` with an `n` and a `value`: `<num n="120" value="12">CXX</num>`                                                                                                                                                                                              | An error when either states another value than the letters'                                                                                                        | None (canonical-latinLit `ec4cd4e`)                             |
| A `<date>` with a `when` over a Roman day: `<p>Occisus est <date when="-0044">Id. Mart.</date></p>`                                                                                                                                                                   | A `DATE` row and the day's row over the same tokens, and no error                                                                                                  | None (2026-12-21)                                               |
| A count linked to a day of one result, which still gives the count several: `<p>Kal. Mart. venit, a. d. vi abit.</p>`, with the count linked to `Kal.`                                                                                                                | The count's row with the parts that its results share, and no error                                                                                                | None (2026-12-21)                                               |
| A count linked to a linked count: `<p>a. d. viii Id. Nov. venimus, a. d. vii Actium, a. d. vi Corcyram.</p>`, with the third day linked to the second                                                                                                                 | The reference and the calendars of the first day, and no error                                                                                                     | None (2026-12-21)                                               |
| A count linked to a day with a month by hand in `<p>a. d. VII Kalendas ei denique Septembris. A. d. III discessit.</p>`                                                                                                                                               | The linked count inherits September and the first day's calendars                                                                                                  | None among the known links (`ec4cd4e`)                          |
| A month by hand for two counts in `<p>ante diem octavum et septimum Kalendas proximi mensis Octobris</p>`                                                                                                                                                             | One month entry for both rows                                                                                                                                      | None among the coordinated counts (`ec4cd4e`)                   |
| The adverb tertium before a day, with `ante` or without: `<p>consul tertium Idibus Martiis obiit.</p>`                                                                                                                                                                | A problem of the configuration, with no entry for the adverb                                                                                                       | None (`ec4cd4e`)                                                |
| The numeral of an office held several times, right before a day: `<p>consul III Idibus Martiis obiit.</p>`                                                                                                                                                            | The third day before the Ides, 13 March, and no error                                                                                                              | None (`ec4cd4e`)                                                |
| A reference with no count of its own, after a counted day and a conjunction: `<p>inter pridie Nonas et Idus Martias</p>`                                                                                                                                              | A problem of the configuration, with no entry for a day of its own                                                                                                 | None (`ec4cd4e`)                                                |
| One count for two references with a month: `<p>tertium Nonas et Idus Maias</p>`                                                                                                                                                                                       | A row for each, the first with its month by hand                                                                                                                   | None (`ec4cd4e`)                                                |
| A count linked to a day with alternative counts: `<p>quintum vel quartum Nonas Maias, tibi iii venit.</p>`                                                                                                                                                            | The linked count's one row, no alternative                                                                                                                         | None (`ec4cd4e`)                                                |
| A word divided between two verses inside a paragraph: `<p>Roma <quote><l>horribile ulti-</l> <l>mosque Britannos</l></quote> est.</p>`                                                                                                                                | Two words and a hyphen, `ulti`, `-` and `mosque`, and no error from the checks                                                                                     | None (PerseusDL's canonical-latinLit `ef6463e8`)                |
| A word divided at the end of the edition's last verse: `<l n="2">horribile ulti-</l>` with nothing after it                                                                                                                                                           | With its expansion, a bare `IndexError` that names no place in the edition                                                                                         | None (PerseusDL's canonical-latinLit `ef6463e8`)                |
| A capital on a common word right after the rest of a divided word: `<l n="1">horribile ulti-</l> <l n="2">mosque Levis est.</l>`                                                                                                                                      | State 0, like a verse's first word, where `Levis` gets 2 after a whole `ultimosque`                                                                                | None (PerseusDL's canonical-latinLit `ef6463e8`)                |
| A divided word whose rest has its start's letters, with other macrons: `<l n="1">de-</l> <l n="2">de</l>` for `dēde`                                                                                                                                                  | The start's macrons for the rest too, `dē`                                                                                                                         | None (PerseusDL's canonical-latinLit `ef6463e8`)                |
| A date inside a Greek or Punic element: `<foreign xml:lang="grc">ναὶ <date when="-0065">τότε</date></foreign>`                                                                                                                                                        | No `DATE` row, and no error from the checks                                                                                                                        | None (2026-12-11)                                               |
| An indented quote inside another one: `<p>Ait: <quote rend="blockquote">Roma est: <quote rend="blockquote">levis.</quote> Et iam.</quote></p>`                                                                                                                        | Two `REND` rows, the inner quote's tokens inside the outer one's, and no error                                                                                     | None (2026-12-11)                                               |

## Prerequisites

This script requires two local APIs to be running on your machine.
Please refer to their respective repositories for setup and installation instructions.

1.  **Morpheus API (Morphological Analysis)**
    -   Provides dictionary lookup and morphological analysis.
    -   **Repository**: [whothefluff/morpheus-perseids-api](https://github.com/whothefluff/morpheus-perseids-api)

2.  **Latin Macronizer API**
    -   Provides macronization (vowel length) analysis.
    -   **Repository**: [whothefluff/latin-macronizer](https://github.com/whothefluff/latin-macronizer)

The script expects the Morpheus API at port 1500 and the Macronizer API at port 8001,
on `localhost` or on the host named in `SERVICES_HOST`.

## Input

-   **Source XML**: the work's,
    such as `data/library/item/phaedrus/phi0975.phi001.perseus-lat2_original.xml` for Phaedrus

## Output

The work's script generates the following files in its directory of `output/library/item/`,
such as `output/library/item/phaedrus/`:

| File                             | Description                                                                                                                                                                                                                                                 |
|----------------------------------|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| `works.csv`                      | Work metadata (id, name, about) and the edition's letters (`uvLowercase`, `uvCapitals`, `ijLowercase`, `ijCapitals`)                                                                                                                                        |
| `authors.csv`                    | Author metadata (id, name, about, image)                                                                                                                                                                                                                    |
| `work_contents.csv`              | Tokenized text with columns: `workId`, `idx`, `word`, `sourceReference`, `properNounState`, `tokenType`, `sentenceIdx`, `wordIdx`, `enclitic`, `expansion`, `ictusBitMask`, `italicBitMask`, `boldBitMask`, `overlineBitMask`, `boxBitMask`, `numeralValue` |
| `work_content_subdivisions.csv`  | Hierarchical structure (books, poems, verses, titles, etc.). `editionLabel` is the subdivision's TEI `n`, preserved as text (`appendix`, `prologus`, `14a`, `3ff`)                                                                                          |
| `work_content_supplementary.csv` | Notes, gaps, the languages of code-switches, and other editorial annotations (`PIPELINE_CONTRACT.md`, section 7). `val` is text, `-0065` too                                                                                                                |
| `work_content_roman_days.csv`    | The Roman days of the text, each with its reference, its offset from it and the day that its results share (`PIPELINE_CONTRACT.md`, "Roman Days")                                                                                                           |
| `author_abbreviations.csv`       | Standard abbreviations for the author (sources: [`ABBREVIATIONS.md`](../../../ABBREVIATIONS.md))                                                                                                                                                            |
| `work_abbreviations.csv`         | Standard abbreviations for the work (sources: [`ABBREVIATIONS.md`](../../../ABBREVIATIONS.md))                                                                                                                                                              |
| `authors_and_works.csv`          | Author-to-work relationships                                                                                                                                                                                                                                |
| `work_macronizations.csv`        | Per-instance macronizations with uncertainty masks (`workId`, `idx`, `macronizedWord`, `uncertaintyBitMask`)                                                                                                                                                |
| `unambiguous_macronizations.csv` | Global stable macronizations (`word`, `macronizedWord`)                                                                                                                                                                                                     |

## How to Run

Ensure the prerequisite APIs are running, then execute the work's script from the project root:

```bash
python -m scripts.library.item.process_phaedrus
```