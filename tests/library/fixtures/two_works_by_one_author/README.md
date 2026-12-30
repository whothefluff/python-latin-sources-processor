# Two works by one author

`carmina_prima` and `carmina_altera`, written as the item scripts write their output.
Both are certain of `et`, `Roma`, `est` and `.`, and macronize them alike.
Carmina Prima is certain that `levis` is lĕvis (also the sentence-initial `Levis`, whose state is 0),
Carmina Altera that it is lēvis, except for one uncertain `levis` (mask 2) that has its own macronization.

Carmina Prima has no books, as the Eclogues have none,
so its references are made of a poem's n and a verse's, and they all look like numbers.
Carmina Altera has one book, with two poems:
poem 10, whose title has the reference 1.10, and poem 10a, which has no title.

Poem 10a's second verse prints `levi's` for lēvis es ("you are smooth"),
a contraction such as Plautus's `locutu's` for locutus es.
Its levi and s are words,
each with its whole word as its expansion (lēvis and es) and its own macronization (lēvi and s, certain),
and the `'` between them is punctuation.

Carmina Prima's third verse, `Idibus illi est XXXX.`, has a date, `Idibus`, under a `DATE` row of `-0065`:
the only row of its supplementary file,
so a reader that guesses the type of its `val` column takes `-0065` for a number.
`Idibus` is Carmina Prima's one Roman day too, the Ides of no month, in its `work_content_roman_days.csv`.
The verse is certain of `illi` as illī,
and its numeral `XXXX` has four masks of four values, italic 1, bold 3, overline 7 and box 15,
so that a swap of two of their columns changes the row.
A box multiplies a numeral by a hundred thousand, and an overline on the same letters is only the box's top,
so `XXXX` is 4,000,000, its `numeralValue`, and its expansion is `quadrāgiēs`.
Poem 10a's third verse, `Auamma illi.`, is Punic under a `LANG` row of `xpu-Latn`,
so its `illi` is a token of type 6, with none of the Latin `illi`'s macrons.

Poem 10a's fourth verse, `Tertium vel pridie Kalendas Apriles est.`, has Carmina Altera's Roman days, 30 and 31 March:
two alternatives over the same tokens, so only `position` tells their rows' keys apart.
Each counts back from the Kalends of April, so its `referenceMonth` is 4 and its `month` 3,
and only one of its two booleans, `isAnAlternative`, is `True`,
so that a swap of its two months or of its two booleans changes the row.
Morpheus knows `tertium` and `kalendas` both capitalized and in lowercase,
so each has two keys in `unambiguous_macronizations.csv`,
and `Tertium`, at the start of its verse, has the state 2.

Once the aggregate merges them, its output is also the reader's import fixture.
