# Release 1.4.0 December 29, 2026

## Validation

- **A table row that fills a `Def-expand` value entry is validated like one that fills a `Def` entry.** With the sidecar entry `(Def-expand/Acc/#, (Acceleration/# m-per-s^2, Red))` every row was `CHARACTER_INVALID` for the slash in `Def-expand/Acc/4.5`. The value is now checked in the definition: `4.5` is valid, `abc` is `VALUE_INVALID` and `4.5 m` is `UNITS_INVALID`.
- **A definition in a sidecar entry that another entry names in curly braces is `DEFINITION_INVALID`**, once per definition, in the sidecar checked without a table: `{"a": {"HED": {"x": "{b}"}}, "b": {"HED": {"p": "(Definition/New, (Red))"}}}`. A name in curly braces is the name of a column, and the entry of a column may not hold a definition. It was reported only for a reference inside a group, once for each string with such a reference.
- **A `"HED"` value that is not a string or a dictionary whose values are strings is `SIDECAR_INVALID`.** It was `UNKNOWN_COLUMN_TYPE` (a number, a list, `null`), `WRONG_HED_DATA_TYPE` (such a value for a category) or `BLANK_HED_STRING` (`null` for a category), which the HED specification does not define. The constant `SidecarErrors.BLANK_HED_STRING` remains defined, but nothing reports it.
- **An empty dictionary is a valid `"HED"` value**: `{"a": {"HED": {}}}` was `BLANK_HED_STRING`. A value of that column in a table is the warning `SIDECAR_KEY_MISSING`, as for any category without an annotation.
- **`HED` as a category key is `SIDECAR_INVALID`**: `{"a": {"HED": {"HED": "Red"}}}` was accepted.
- **Empty curly braces in a sidecar string are `SIDECAR_BRACES_INVALID`**: `(Red, {})` was accepted. Nested braces such as `{{b}}` are reported once, not twice.
- **Six inputs with one defect give one error, not two.** `(Onset, Def)` is `TAG_REQUIRES_CHILD`; `(Onset/#, Def/MyDef)` is `TAG_EXTENSION_INVALID`; `Item/Blech/# g` is `PLACEHOLDER_INVALID`; a comma that seems missing only because of an unmatched parenthesis (`)Red(`, `Description/a(b`) is `PARENTHESES_MISMATCH` alone; a bad value written in a `Def-expand` tag and again in its group is reported at the `Def-expand` tag; and a bad value or unit in a `Def-expand` group is not also reported as a difference from the definition (any other difference still is).
- **A non-ASCII character in a text value is valid under standard schemas earlier than 8.3.0.** Every character above 127 anywhere in a HED string was `CHARACTER_INVALID` under `8.0.0` to `8.2.0`, so `Description/Caf<U+00E9> au lait` was rejected. The `text` character set of a textClass value includes non-ASCII characters under every version, so it is now valid. Before `8.3.0` a nameClass value and a tag extension are still ASCII only: `Label/caf<U+00E9>` is `CHARACTER_INVALID` and `Item/caf<U+00E9>` is now `TAG_EXTENSION_INVALID` (was `CHARACTER_INVALID`). Nothing changes under `8.3.0` and later.
- **A `Def-expand` group whose contents differ from the definition in the case of a value is `DEF_EXPAND_INVALID`.** Tag names are compared without regard to case and values exactly as written, so with the definition `(Definition/MyColor, (Label/Pie))` the string `(Def-expand/MyColor, (Label/pie))` was accepted and is now reported; the same holds for a placeholder value (`(Def-expand/MyDef/abc, (Label/ABC))` against `(Definition/MyDef/#, (Label/#))`). `(Def-expand/mycolor, (Label/Pie))`, `(Def-expand/MyColor, (label/Pie))` and contents in another order are still valid.
- **An onset is a number only when it is a `numericClass` value**, with the spaces around it removed: the numbers of the BIDS number format. `Infinity` and `inf` were read as an infinite time, so a row with such an onset took part in the order of the rows (`ONSETS_UNORDERED`) and could hold `Onset` or `Delay`; they now have no time, like `n/a`. A tab or a newline around an onset is no longer removed. The new `df_util.onset_numbers` reads onsets in validation, sorting, `filter_series_by_onset`, `split_delay_tags` and `EventManager`.
- **A negative `Duration` or `Delay` value is `TEMPORAL_TAG_ERROR`** (specification 3.2.8.4; Appendix B, `TEMPORAL_TAG_ERROR` p). `(Duration/-3 s, (Red))` and `(Delay/-2 s, (Red))` were valid. The limit is the `minValue` of the tag's entry in `reserved_tags.json` (Appendix A.3), which with `maxValue` is new in that file; the number is compared as written, before any unit conversion, so `Duration/-0.5 ms` and `Duration/-3` are also errors. Zero is allowed. The packaged `hed/validator/data/reserved_tags.json` is the current file of the specification.
- **`tagGroup` and `topLevelTagGroup` are inherited by a tag that takes a value** (specification 3.2.7.2). The inheritance of schema attributes stopped at a node with a `#` child, so with a library tag `Grp-parent {tagGroup}` and its child `Grp-valued/#`, `Grp-valued/abc` outside a group was valid; it is now `TAG_GROUP_ERROR`, and likewise for `topLevelTagGroup`. `unique`, `reserved`, `isPartOf`, `relatedTag` and `suggestedTag` now pass such a node too; `extensionAllowed` still does not (3.2.5). No released schema has a `tagGroup` or `topLevelTagGroup` tag whose descendants take a value. `SchemaComparer` compares inherited attributes, so it now reports a tag with a `#` child whose ancestor's `suggestedTag` changed (`score_1.0.0` against `score_1.1.0`: 173 changed tags, was 80).
- **An extension of a `requireChild` tag is not `TAG_REQUIRES_CHILD`** (specification 3.2.4: a value, a descendant or an extension satisfies `requireChild`). `Language-item-property/My-thing` (`lang_1.2.0`) also gave `TAG_REQUIRES_CHILD`, and `Sleep-stage-reached/My-stage` (`score_2.2.0`) gave it besides `TAG_EXTENSION_INVALID`. Only tags without a `#` child were affected; no standard schema tag is. ([#1562](https://github.com/hed-standard/hed-python/issues/1562))
- **A namespace prefix with no tag after it is `TAG_EMPTY`** (specification 3.2.7.3; Appendix B, `TAG_EMPTY` d). With `ts:8.5.0` loaded, `ts:`, `ts:Red, ts:` and `(ts:Red, (ts:))` were `TAG_INVALID`, "'' in ts: is not a valid base HED tag".
- **Misplaced slashes are reported once per tag**, at the first one (specification Appendix B, `TAG_INVALID` c). `/Event/` gave two identical `TAG_INVALID`, one for the leading slash and one for the trailing slash, and `Vehicle//Boat//Tanker` gave one for each `//`. Each tag with a misplaced slash is still reported: `/Event/, Red//Blue` gives two.
- **A namespace prefix with invalid characters is reported once.** `sc1:Red` gave two `TAG_NAMESPACE_PREFIX_INVALID`, "Prefixes can only contain alpha characters" and "has unknown namespace"; no schema can have such a prefix, so the second followed from the first. Only the first is reported. A prefix of letters that has no schema (`sca:Red`) is still reported as an unknown namespace.
- **Invalid characters are reported once per value and once per string**, at the first one. `Label/a$b$c` gave one `CHARACTER_INVALID` for each `$`, and `Label/{response_time}` in a sidecar gave two `SIDECAR_BRACES_INVALID`, one for each brace; each is one defect of its tag. The string-level check (`[ ] ~ "`, control characters, and curly braces where they are not allowed) also stops at the first character. A `#` and another invalid character in one value are still two problems (`Label/a#?`).
- **A `Def` or `Def-expand` tag inside a definition is always `DEFINITION_INVALID`** (specification Appendix B, `DEFINITION_INVALID` c). When the tag named a definition that was not among those collected so far, such as one supplied with `extra_def_dicts` or defined later in the same sidecar, `(Definition/Blech, (Red, Def/MyColor))` was reported as `DEF_INVALID`, "cannot be matched to definition", and the contents of the definition were not checked.
- **A `Def` or `Def-expand` tag with no value is reported once**, as `TAG_REQUIRES_CHILD` (specification Appendix B, `TAG_REQUIRES_CHILD` a). `Def, Red` and `(Blue, Def)` also gave `DEF_INVALID`, and `(Def-expand, (Red))` also gave `DEF_EXPAND_INVALID`, for a definition name that is not there.
- **A blank or other invalid character inside a tag name is reported once**, as `TAG_INVALID` (specification 3.2.2; Appendix B, `TAG_INVALID` a and d). `Sensory- event`, `Red Blue`, `Sensory$event` and `Red$` also gave `CHARACTER_INVALID` for the character, although the tag that is not in the schema is the one defect. A `#` in a tag name (`Red#`, `Label#`, `#/x`) is treated the same way; a `#` after a slash of the tag (`Label/a#b`, `Event/Sens#ory`) is still `PLACEHOLDER_INVALID`.
- **Same-name definitions that differ are always `DEFINITION_INVALID`** (specification Appendix B, `DEFINITION_INVALID` h). When the two definitions came from separate sources, such as a sidecar validated with `extra_def_dicts` or two `DefinitionDict` objects merged into one, the issue carried the code `DUPLICATE_DEFINITION`, which is not a HED error code. Two differing definitions in one sidecar were already `DEFINITION_INVALID`, and identical repeats are still not an error.
- **The same `Onset`, `Offset` or `Inset` group twice at one time is reported once**, as `TAG_EXPRESSION_REPEATED`. `(Def/MyDef, Onset), (Def/MyDef, Onset)` in one row, in two rows with the same onset, or with one of the groups placed there by a `Delay` (`(Def/MyDef, Onset, Delay/2 s)` at onset 1.0 and `(Def/MyDef, Onset)` at 3.0) also gave `TEMPORAL_TAG_ERROR` for the same defect. Two groups of one anchor that differ, such as `(Def/MyDef, (Green), Onset)` and `(Def/MyDef, Onset)`, are still `TEMPORAL_TAG_ERROR` (specification Appendix B, `TEMPORAL_TAG_ERROR` i). `OnsetValidator.validate_temporal_relations` has a new optional argument, `repeat_reported`.
- **A tag with an unfilled `#` is no longer counted as repeating another tag** (specification 3.2.9.3, rule 10). The sidecar `{"a": {"HED": "(Label/#, {b})"}, "b": {"HED": "Label/#"}}` was `TAG_EXPRESSION_REPEATED`, alone and with every table, because the substitution `(Label/#, Label/#)` was compared as two equal tags. It is now valid, as is a row that gives `left` and `right`; a row that gives `left` twice is still `TAG_EXPRESSION_REPEATED` when it is assembled. A group that holds a tag with an unfilled `#` is treated the same way, and a repeat of tags without a placeholder (`(Label/#, Red, Red)`) is still reported in the sidecar.
- **A definition in the sidecar entry of a column that the table has is `DEFINITION_INVALID`** (specification 3.2.8.1; Appendix B `DEFINITION_INVALID`). Definitions belong in a dummy entry, whose key is not a column name. `{"trial": {"HED": {"go": "(Definition/MyDef, (Red))"}}}` with a `trial` column was accepted, and the definition became the annotation of the rows with `go`; it is now reported when the table is validated with its sidecar, once for each definition at the sidecar entry, whatever the rows hold (new method `SpreadsheetValidator.validate_definition_columns`). The sidecar validated alone still passes, because only the table knows its columns. A dummy entry may hold its definitions as a dictionary of annotations or as a single HED string, as before; a single-string entry without a `#`, such as `{"defs": {"HED": "(Definition/MyDef, (Red))"}}`, passed alone but its definitions were not gathered, so `Def/MyDef` in the table was `DEF_INVALID`, and they are gathered now.
- **Two `Event-context` errors are now reported as `TAG_GROUP_ERROR`** (specification 3.2.8.5; Appendix B `TAG_GROUP_ERROR` f and g): a `Def-expand` group at any level of an `Event-context` group, such as `(Event-context, ((Def-expand/MyColor, (Label/Pie))))` (an entry refers to a definition by `Def`), and an `Event-context` tag in a table without an `onset` column. The bundled `reserved_tags.json` is replaced by the published one, in which `Event-context` is timeline only; `Onset`, `Offset`, `Inset` and `Delay` in such a table are still `TEMPORAL_TAG_ERROR`, and an `Event-context` group in a row whose onset is `n/a` is not an error.
- **A `#` where placeholders are not allowed is reported once**, as `PLACEHOLDER_INVALID`. `Label/#` also gave `CHARACTER_INVALID`, `Acceleration/#` `VALUE_INVALID`, and `Def/Acc/#` a second `PLACEHOLDER_INVALID`. Units written after the `#` are still checked: `Acceleration/# fish` gives `PLACEHOLDER_INVALID` and `UNITS_INVALID`. ([#1542](https://github.com/hed-standard/hed-python/issues/1542))
- **A bad value in a `Def` or `Def-expand` tag is reported once, as `DEF_INVALID` or `DEF_EXPAND_INVALID`** (specification Appendix B, reason c). `Def/Freq/abc` gave `VALUE_INVALID` plus a `DEF_INVALID` copy of it; `Def/Freq/3 xyz` and a definition without units (`Def/Num/abc`) gave only `UNITS_INVALID` or `VALUE_INVALID`. A deprecated unit in the value keeps its `ELEMENT_DEPRECATED` warning. ([#1542](https://github.com/hed-standard/hed-python/issues/1542))
- **"Problem spans string indexes" appears once in a message.** `HedString` validation with warnings on added it twice (`Item/MyExt` in `TAG_EXTENDED`), and in a sidecar string that holds a definition the doubled message kept a warning from being recognized as already reported, so it was listed twice. ([#1542](https://github.com/hed-standard/hed-python/issues/1542))
- **A misplaced definition in a sidecar is reported for the rule it breaks** (specification Appendix B, `DEFINITION_INVALID` a and k). A definition that is not in a top-level group, `((Definition/X))` or a bare `Definition/X`, gets reason a only; it also got reason k, and a valid definition beside it, as `(Definition/A)` in `(Definition/A), ((Definition/B))`, was blamed too. Reason k now says what is wrong: a string with a definition may hold only definition groups (`Red, (Definition/X)`), or an entry holds definitions and other annotations. The message for a definition where none is allowed is unchanged. ([#1542](https://github.com/hed-standard/hed-python/issues/1542))
- **String and sidecar validation are faster**: about 15 percent for strings (1,791 assembled rows of the `eeg_ds003645s_hed_demo` test dataset), and 40 to 55 percent for a sidecar of 9 to 12 columns. The forbidden-character set is built once, and the annotations of the columns a sidecar string references are collected once per sidecar instead of once per string. ([#1542](https://github.com/hed-standard/hed-python/issues/1542))
- **Blanks and slashes inside a value are judged by the value class, not as `TAG_INVALID`** (specification 3.2.2, `TAG_INVALID` b and c): `Description/left / right`, `Description/This is  text`, `Description/a//b` and `Description/abc/` are now valid, `Label/my  label` and `Label/a//b` give `CHARACTER_INVALID`, and `Duration/3  ms` gives `UNITS_INVALID`. A blank next to a slash of the tag path or of the slash that begins a value (for `Definition`, `Def` and `Def-expand` also the slash before the second part) stays `TAG_INVALID`: `Description/ abc`, `Def/Note/ left`, `Event/ Sensory-event`; so do leading, trailing and consecutive slashes in the tag path and an empty value (`Description/`). ([#1532](https://github.com/hed-standard/hed-python/issues/1532))
- **Namespace names are case-insensitive** (specification 3.1.1): with `ts:8.4.0` loaded, `TS:Red` is valid and `ts:Red, TS:Red` is `TAG_EXPRESSION_REPEATED`; `['ts:8.5.0', 'TS:8.4.0']` is one namespace group and fails to load (`SCHEMA_LOAD_FAILED`). ([#1530](https://github.com/hed-standard/hed-python/issues/1530))
- **Two version specifications fail to load with `SCHEMA_LOAD_FAILED`** (specification 3.1.1, `SCHEMA_LOAD_FAILED` g and h): a standard schema version earlier than 8.0.0 (`7.2.0`, was `FILE_NOT_FOUND`), and a namespace name that is not made of ASCII letters only (`v2:`, or a namespace with an accented letter; `v2:` was `SCHEMA_LIBRARY_INVALID`, a non-ASCII letter was accepted). ([#1522](https://github.com/hed-standard/hed-python/issues/1522))
- **`TILDES_UNSUPPORTED`, `UNITS_MISSING` and `VERSION_DEPRECATED` are removed**, as in specification 4.0.0: `ValidationErrors.TILDES_UNSUPPORTED` and `ValidationErrors.VERSION_DEPRECATED` no longer exist, and a tilde is reported under the key `CHARACTER_INVALID` (the reported code was already `CHARACTER_INVALID`; the message keeps its replacement advice and now also says which characters are forbidden). ([#1522](https://github.com/hed-standard/hed-python/issues/1522))
- **A schema version that does not exist is `SCHEMA_LOAD_FAILED`**, as in the JavaScript tools: `load_schema_version(["8.5.0", "testconflict_99.0.0"])` raised a `HedFileError` with the code `FILE_NOT_FOUND`, which is not a HED error code. A schema file given by path that cannot be opened is still `FILE_NOT_FOUND`.
- **Schema compliance reports a changed standard schema item in a merged library file** as `SCHEMA_LIBRARY_INVALID`: an item without `inLibrary` that has another description, other attributes or another parent than in the standard schema partner, or that the partner does not have. Items the file leaves out are not reported, nor is an attribute whose definition it leaves out. The file loads as before.
- **Schema compliance reports a partnered library whose `withStandard` is earlier than 8.2.0** as `SCHEMA_LIBRARY_INVALID` (specification 3.1.2.1, reason c), first, before the attribute and character issues such a partner brings with it (which are still listed). The compliance summary has a new first check, `partner_version`. ([#1523](https://github.com/hed-standard/hed-python/issues/1523))
- **An error in a sidecar string that holds a definition is reported once**, not twice, by `Sidecar.validate` and `TabularInput.validate` (for example `UNITS_INVALID` for `(Definition/Fast/#, (Speed/# furlongs))`). ([#1528](https://github.com/hed-standard/hed-python/issues/1528))
- **A tag extension may contain only `name` characters** (letters, digits, hyphen, underscore, and from 8.3.0 non-ASCII), as specification 3.2.5 rule 2 requires. Period, plus, caret, blank, and colon were accepted before (`Item/my.ext`, `Item/a b`) and are now errors. Any character outside `name` in an extension, including ones that were already errors such as `$`, is now reported as `TAG_EXTENSION_INVALID` (Appendix B, reason b) instead of `CHARACTER_INVALID`, naming the character and its position. `#` stays `PLACEHOLDER_INVALID`. ([#1471](https://github.com/hed-standard/hed-python/issues/1471))
- **Assembled validation is about 2 to 4 times faster** on large tables: about 4.3 s -> 1.0 s for 20,000 rows with an `onset` column, and 2.3 s -> 1.0 s without one. Rows are assembled once, a row with a numeric onset is no longer parsed and discarded before the onset checks, and merged rows are no longer checked a second time. ([#1481](https://github.com/hed-standard/hed-python/issues/1481))
- **A repeated tag in rows merged at one onset is reported once**, not twice. ([#1481](https://github.com/hed-standard/hed-python/issues/1481))
- **A row whose onset is `n/a` is validated wherever it is.** Such a row was skipped unless it was the last row of the file, so its assembled-row errors (for example a tag repeated across the `HED` column and the sidecar) went unreported. ([#1481](https://github.com/hed-standard/hed-python/issues/1481))
- **`n/a` onsets no longer cause `ONSETS_UNORDERED`**: only the numeric onsets must be in order. `EventManager` still requires every onset to be numeric.
- **The HED string context of a `TEMPORAL_TAG_ERROR` for an unconvertible `Delay`** (`(Delay/3 month, (Red))`) keeps the `Delay` group; it was removed after the issue was made.
- **Errors that were missed are now reported** (hed-tests cases added in hed-tests #99):
  - Misnested parentheses with equal counts, such as `(Red)), ((Blue)` and `)(Red)(` (`PARENTHESES_MISMATCH`).
  - A `#` that is not the whole value of its tag, such as `Label/x#`, `Label/#x` or `Age/##`, in a sidecar or a definition (`PLACEHOLDER_INVALID`, specification Appendix B reason f). Units after one blank (`Frequency/# Hz`) are not part of the value. A definition containing `Age/##` now gets this code instead of `DEFINITION_INVALID`.
  - A curly-brace reference whose name has characters other than letters, digits, hyphen and underscore, such as `{my.col}`: it was ignored, so an unknown column went unreported and a known one was never substituted (`SIDECAR_BRACES_INVALID` when unknown). A name with a comma or parenthesis is still not a reference, since a reference must parse as one tag. A `#` in a referenced name (`{col#1}`) is no longer filled with the row value when the HED is assembled.
  - A definition beside other tags in a sidecar entry, categorical or value, such as `(Definition/MyDef, (Red)), Label/#` (`DEFINITION_INVALID`). An entry that holds only definitions is still valid.
  - A `HED` key below the second level of an entry that also has a valid one, such as in `Levels` (`SIDECAR_INVALID`).
  - Units in a `Def` value checked against the definition's placeholder tag with its units: `Def/Freq/3 kHz` with `(Definition/Freq/#, (Frequency/# Hz))` gives `Frequency/3 kHz Hz` (`DEF_INVALID`).
- **The sidecar check of curly-brace references fills one referenced column at a time** (specification 3.2.9.3 rule 10, as narrowed for 4.0.0): each annotation of each referenced column is substituted with the other references removed, and the string is checked once with all references removed. Every combination was checked before, which cost the product of the columns' annotation counts (6 references of 10 annotations each: about 1.8 million substitutions for one string; now 61). A substitution with a removal is checked for `TAG_EXPRESSION_REPEATED` only, so the other string checks run in the sidecar only for a string with one referenced column. An error that needs two referenced columns filled, such as the repeat in `({color}, {shade})` when both give `Red`, is no longer reported for the sidecar alone; it is reported when a row with those values is validated.
- **A removed curly-brace reference is a substitution for the repeated-expression check** (specification 3.2.9.3 rules 3 and 10): any referenced column can be `n/a` or blank in a row, so a sidecar that validated clean can now report `TAG_EXPRESSION_REPEATED`. `(Red, {HED}), (Red)`, `(Red, {color}), (Red)` and `(Red, {rt}), (Red)` are errors whatever the annotations of `color` or `rt`, since such a row assembles to `(Red), (Red)`. For `{HED}`, whose content is known only per row, the removal is the only substitution, and a string that references it is not checked for group rules or anything else in the sidecar; those errors are found when each row is assembled. A combination with a removal reports only repeats, and a repeat found by several combinations is reported once.
- **An empty line or a line with the wrong number of cells in a `.tsv` file is `TABULAR_INVALID`** (specification 3.2.10, Appendix B reasons e and f): every such line is reported by its file line (`ec_row`, the first line is 1), with the cell count found and expected for (f), and the rows of the file are then not validated. Before, an empty or blanks-only line was skipped, a short row was padded with `n/a`, a long first data row lost its extra cells, and a long later row raised `HedFileError`; such a file now loads, records the lines in the new `BaseInput.line_problems`, and refuses `assemble` with `HedFileError` `INVALID_FILE_FORMAT`. An empty first line is a blank column name, a line of only blanks in a one-column table is a value (padded, reason d, if the column is annotated), and lines end at LF or CRLF only: a lone CR stays inside its line. A clean file's row numbers are therefore always its file lines. Excel, DataFrame input and a text file read with `has_column_names=False` are not checked. ([#1475](https://github.com/hed-standard/hed-python/issues/1475))
- **`annotation_util.df_to_hed` with `description_tag=True` no longer adds a `Description` tag beside definitions**, which made the sidecar invalid; the description stays in the `Levels` or `Description` text.
- In a file without an `onset` column, the `char_index` of an assembled-row issue now counts in the assembled string with `", "` between cells, as for files with onsets (one more per earlier cell than before).
- **A deprecated unit or unit modifier is `ELEMENT_DEPRECATED`** (a warning, Appendix B reason b), such as a unit with `deprecatedFrom` or a unit written with a deprecated modifier; the message names the unit or modifier. It is reported where the unit is written: in a definition that writes it, not again at each `Def`, and at a `Def` or `Def-expand` only when the unit is in its value. A value column's template or definition reports its deprecated elements once, not again for each value in the table; a unit in a value is reported for each distinct value. ([#1506](https://github.com/hed-standard/hed-python/issues/1506))
- **An empty or blank-only annotation in a categorical sidecar entry is `SIDECAR_INVALID`** (specification 3.2.9.2, Appendix B reason f), such as `{"trial": {"HED": {"go": " "}}}`; a column value with no annotation is given `n/a`. An empty annotation was `BLANK_HED_STRING` and one of blanks gave nothing. A tab-only annotation is still `CHARACTER_INVALID`. ([#1508](https://github.com/hed-standard/hed-python/issues/1508))
- **`STYLE_WARNING` is no longer reported**, as specification 4.0.0 removed it: a lowercase tag such as `Event/sensory-event` gives no issue. Capitalization is a convention with no code (3.1.5.1). The constant `ValidationErrors.STYLE_WARNING` and `TagValidator.check_capitalization` are removed. The schema check `SCHEMA_INVALID_CAPITALIZATION` is unchanged. ([#1514](https://github.com/hed-standard/hed-python/issues/1514))
- **Repeated tag expressions compare values with case** (specification 3.2.3): node names, a tag extension and a definition name compare without regard to case, but the value that replaces `#` compares exactly as written, units included. `Label/abc, Label/ABC` and `Def/MyDef/abc, Def/MyDef/ABC` are no longer `TAG_EXPRESSION_REPEATED`; `Label/abc, label/abc` and `Red/Blech, Red/blech` still are. Only validation changes: `HedTag` equality and hashing, and so search and analysis, still ignore case. ([#1507](https://github.com/hed-standard/hed-python/issues/1507))
- **Identical definitions in one HED string are one definition** (specification 3.2.8.1, `DEFINITION_INVALID` i): `(Definition/X, (Red)), (Definition/X, (Red))` is no longer `TAG_EXPRESSION_REPEATED`. Two definitions are identical when they have the same name, placeholder form and contents in any order, compared as above, so `(Definition/X, (Label/abc))` and `(Definition/X, (Label/ABC))` are different definitions of `X` and are `DEFINITION_INVALID`. ([#1520](https://github.com/hed-standard/hed-python/issues/1520))
- **Issues with seven more Appendix B codes link to their entry**: `ONSETS_UNORDERED`, `SCHEMA_LOAD_FAILED`, `TABULAR_INVALID`, `SCHEMA_ANNOTATION_INVALID`, `SCHEMA_DEPRECATION_ERROR`, `SCHEMA_HED_ID_INVALID` and `SCHEMA_MISSING_EXTRA` are now in `known_error_codes`, so `create_doc_link` (and the `url` key that `iter_errors` adds to an issue) gives their specification Appendix B URL instead of none. The codes reported are unchanged.
- **`unique` and `topLevelTagGroup` on a tag that has descendants are handled as inherited** (specification 3.2.10.3 and 3.2.7.2). No released schema has such a tag, so results change only for a schema that adds one. With `Uniq-thing` unique and `Top-thing` and `Top-other` `topLevelTagGroup`: a tag whose name only starts with the name of a unique tag is not counted (`Uniq-thing, Uniq-thing-other` is valid, was `TAG_NOT_UNIQUE`); a repeated descendant is reported once, naming the topmost unique tag (`Uniq-child, (Uniq-child, Red)` gave `TAG_NOT_UNIQUE` twice); and a top-level group with more than one `topLevelTagGroup` tag is `TAG_GROUP_ERROR` (`(Top-thing, Top-child)` and `(Top-thing, Top-other)` were valid). A reserved tag keeps the rule of its row in `reserved_tags.json`, so `Delay` beside `Onset`, `Offset`, `Inset` or `Duration` stays valid. The `required` attribute of standard schemas before 8.3.0 is matched the same way: a tag whose name only starts with the name of a required tag no longer satisfies it. ([#1544](https://github.com/hed-standard/hed-python/issues/1544))
- **A `Delay` group is validated without its `Delay` at the delayed time** (specification 3.2.8.4). What is placed at the row's time plus the delay is the inner group of a group whose only reserved tag is `Delay`, or the group with the `Delay` tag removed when `Delay` accompanies `Onset`, `Offset`, `Inset` or `Duration`, so `(Delay/2 s, (Red))` at onset 1.0 and `(Red)` at 3.0 are now `TAG_EXPRESSION_REPEATED`. A group whose form is invalid is still checked as written. `split_delay_tags` takes a new optional `place_without_delay` argument; without it the result is unchanged.

## Schema compliance

- **An unmerged JSON library file with rooted tags no longer gives a false `SCHEMA_LIBRARY_INVALID`** ("Found rooted tag ... as a non root node") for each of them. JSON stores the full path of every tag, so a rooted tag is under the partner tag that it names. A rooted tag under another tag is reported, and one that names a tag the partner does not have does not load, as in the other formats.
- **A MediaWiki, XML or TSV schema without a Sources, Prefixes or External annotations section is `SCHEMA_SECTION_MISSING` from `check_compliance`**, once for each absent section, as a JSON schema already was. Every section is required and may be empty. The schema still loads. For TSV, an absent file of one of these sections counts where the schema loads without it (standard schemas before 8.4.0 and their libraries); from 8.4.0 a missing file still fails to load. Dataframes given in memory (`from_dataframes`) load without these keys at any version, and an absent one is reported the same way. The released files of standard schemas 8.0.0 to 8.3.0 and of the libraries without these sections (lang 1.0.0, score 1.0.0 to 2.0.0, testlib 1.0.2, and the MediaWiki files of testlib 2.0.0 to 3.0.0) now report it. A library is reported for its own file only, not for sections its standard schema partner lacks.
- **The `SCHEMA_LIBRARY_INVALID` message for a library row with the key of a partner row no longer says the library is unmerged.** It is also reported for a row of a merged library file, so the message now says that the rows of a library, in its unmerged or merged file, are only its own.
- **A boolean schema attribute written with a value is `SCHEMA_ATTRIBUTE_VALUE_INVALID`** (specification 3.1.4.7 rule 11; Appendix B, reason b). An attribute that has the `boolRange` property is its name alone (`takesValue`); `takesValue=true`, `requireChild=True` and `takesValue=false` were accepted silently. The attribute is still read as true whatever is written, so such a schema loads and validates annotations as before. The released `lang_1.0.0`, `lang_1.1.0` and `lang_1.2.0` write `requireChild=True` once and `takesValue=true` three times, and each now reports four errors from `check_compliance`.
- **A rooted node of a merged library schema that is not a direct child of its anchor is `SCHEMA_LIBRARY_INVALID`** (specification Appendix B, reason e). Only a rooted node at the top level of a merged schema was reported; a node with `rooted=Event` placed under `Event/Sensory-event`, or under another tag, was accepted. No library schema in hed-schemas is affected. A misplaced rooted node whose anchor is not in the schema is also no longer given a second report, `SCHEMA_ATTRIBUTE_VALUE_INVALID` "has an invalid rooted": every `rooted` error is `SCHEMA_LIBRARY_INVALID`.
- **The character checks of a schema read the specification's `character_sets.json`**, the file the validator already uses for values, instead of a separate table in `hed_schema_constants.py`. Three results differ. A double quote in a description is `SCHEMA_CHARACTER_INVALID` (`text` excludes it). A period in a node name or other element name is `SCHEMA_CHARACTER_INVALID` unless the element declares it with `allowedCharacter` (`name` has no period). The control characters with codes 128 to 159 are no longer accepted as `nonascii`. No schema in hed-schemas gains an issue. `hed_schema_constants.character_types` and `banned_delimiters` are removed.
- **Invalid characters in a description are reported once per description**, at the first one (specification Appendix B, `SCHEMA_CHARACTER_INVALID` e). A description ending in `{}[]` gave four `SCHEMA_CHARACTER_INVALID`.
- **`takesValue`, `unitClass` or `valueClass` on a node that is not a `#` placeholder is `SCHEMA_ATTRIBUTE_INVALID`** (specification Appendix B, `SCHEMA_ATTRIBUTE_INVALID` c and its table of invalid usage locations). It was reported as `SCHEMA_ATTRIBUTE_VALUE_INVALID`, which is for a non-boolean attribute whose value is wrong; here the value is not at fault, and `takesValue` is boolean. The message is unchanged.
- **A bad `hedId` is reported as `SCHEMA_HED_ID_INVALID`** (specification Appendix B, reasons a-d: malformed, outside the range of its schema, used by two entities, or changed from the previous release). It was reported as `SCHEMA_ATTRIBUTE_VALUE_INVALID`; the checks and messages are unchanged.
- **A retired `hedId` is `SCHEMA_HED_ID_INVALID`** (specification Appendix B, reason e): an entity whose `hedId` is listed under `retired_ids` in `library_data.json` with a `removed_in` version not later than the schema's version. In an 8.5.0 schema, `hedId=HED_0011644` (the id of `uV`, removed in 8.5.0) is now reported; 8.4.0, which still lists `uV` with it, is not.
- **Unit names are case-sensitive in the schema** (specification 3.1.4.4, `SCHEMA_DUPLICATE_NODE` d): `volt` and `Volt` are different units and may be listed together, in one unit class or in two; before, a unit without `unitSymbol` was compared without case, so the pair was `SCHEMA_DUPLICATE_NODE`. The same name listed twice, in one class or in two, is still `SCHEMA_DUPLICATE_NODE`. `schema.units[name]` now finds only the exact name (`schema.units["Hertz"]` returned `hertz`). Units in annotations were already matched with their case.
- **An External annotations row whose prefix is not a Prefixes row is `SCHEMA_ANNOTATION_INVALID`** (specification Appendix B, reason e, a warning), for 8.5.0 and later and for libraries partnered with them; a partner's Prefixes rows count as the library's own.
- **A schema property carries no attribute other than `hedId`** (specification 3.1.4.8): any other attribute on a property, `deprecatedFrom` included, is now `SCHEMA_ATTRIBUTE_INVALID`. Before, `deprecatedFrom` on a property was accepted, and a deprecated property used by a non-deprecated schema attribute gave `SCHEMA_DEPRECATION_ERROR`; that check (Appendix B reason e) is retired. Such a schema still loads and is written back unchanged. ([#1511](https://github.com/hed-standard/hed-python/issues/1511))
- **The comma is allowed in the prologue and epilogue** (specification 4.0.0, Appendix B `SCHEMA_CHARACTER_INVALID` d), in schemas of every version. ([#1505](https://github.com/hed-standard/hed-python/issues/1505))
- **`SCHEMA_CHARACTER_INVALID` and `SCHEMA_ATTRIBUTE_VALUE_INVALID` for a unit class on a non-placeholder are errors**, not warnings, as Appendix B gives them. `check_compliance(check_for_warnings=False)` now reports them, so the schema scripts (`validate_schemas`, `hed_convert_schema`) stop at compliance for a schema that has them. Of the bundled schemas, `8.0.0`, `8.1.0`, `8.2.0` and score `1.0.0` to `1.2.0` now have compliance errors (they had only warnings, or fewer errors). ([#1515](https://github.com/hed-standard/hed-python/issues/1515))
- **A merged partnered library may not repeat a key of its partner's Sources, Prefixes or External annotations either**. A row marked `inLibrary` with the key of a partner row, in any capitalization, is `SCHEMA_LIBRARY_INVALID` even with the partner row's contents, loaded alone or in a group with other libraries, merged or unmerged. The file loads and the row is kept once, as the partner's.
- **An unmerged partnered library may not repeat a row of its partner's Sources, Prefixes or External annotations** (Appendix B `SCHEMA_LIBRARY_INVALID` h): a row with the same key as a partner row (`source`; `prefix`; `prefix` and `id`) is now `SCHEMA_LIBRARY_INVALID`, whatever its other columns. The check applies to every unmerged partnered library. The released `lang` 1.1.0 and `score` 2.1.0 repeat partner rows: they load and validate as before, but `check_compliance` now reports `SCHEMA_LIBRARY_INVALID` for them. ([#1504](https://github.com/hed-standard/hed-python/issues/1504))
- **An unmerged save of a partnered library no longer writes its partner's rows.** Before, a merged library saved unmerged wrote every partner row of a Sources, Prefixes or External annotations section in which the library had no row of its own (a merged load could not tell them apart), giving a file that breaks `SCHEMA_LIBRARY_INVALID` h. An unmerged save now drops any row whose key is the key of a partner row. The bundled unmerged XML of `lang` 1.2.0 and `score` 2.2.0 had such rows, though their released files do not: it is replaced by the copies regenerated in hed-schemas `schemas_xml_unmerged/`, which load to the same schemas and are compliant. ([#1504](https://github.com/hed-standard/hed-python/issues/1504))
- **An unrecognized schema header attribute is `SCHEMA_HEADER_INVALID` from `check_compliance`**, not a load failure (specification 3.1.4.1, Appendix B reason b): a schema with `unknownAttribute="other"` in its header now loads, keeps the attribute, and every writer (MediaWiki, XML, JSON, TSV) writes it back unchanged. A header that cannot be parsed, has no `version`, or has an invalid library name still fails to load. ([#1510](https://github.com/hed-standard/hed-python/issues/1510))
- **A schema without its prologue, its epilogue, or a Sources, Prefixes or External annotations section is `SCHEMA_SECTION_MISSING` from `check_compliance`**, in every format, once per absent section; the section loads as empty. The new attribute `HedSchema.missing_sections` lists the absent sections; it is not saved or compared. The released files of mouse 1.0.0 (XML and JSON, no epilogue, which the XML writer left out when empty) and testlib 2.1.0 and 2.2.0 (XML and JSON) now report it. Every writer now writes the prologue and epilogue, even when empty. A schema file without any other section does not load (see Schema loading). ([#1466](https://github.com/hed-standard/hed-python/issues/1466))
- **A MediaWiki or XML schema whose sections are out of order loads and is reported by `check_compliance`.** The MediaWiki reader already recorded it; the XML reader now records each top-level section that comes after a section it must precede. The code is `SCHEMA_SECTION_MISSING` with a message that says the section is out of order, until the HED specification names a code for order.
- **A double quote in the prologue or epilogue is `SCHEMA_CHARACTER_INVALID`** (specification 3.1.4.2 and 3.1.4.9; Appendix B, `SCHEMA_CHARACTER_INVALID` d). Both take the characters of `text` with the comma and newline, and `text` has no double quote; the prologue and epilogue were checked against a set that kept it. The released `score` `1.0.0`, `1.1.0` and `1.2.0` now report four errors each, and `score` `2.0.0` twelve, one for each double quote in the epilogue.
- **Unit class, value class, schema attribute and schema property names are case-insensitive** (specification 3.1.5; Appendix B, `SCHEMA_DUPLICATE_NODE` e). Two names in one of these sections that differ only in case, such as `timeUnits` and `TimeUnits`, are now `SCHEMA_DUPLICATE_NODE`; they were two entries. A name used in another case names the defined element: `{TakesValue}` on a placeholder is `takesValue`, `unitClass=TimeUnits` is `timeUnits`, `valueClass=NumericClass` is `numericClass`, and a schema attribute with `{TagDomain}` has the property `tagDomain`. Such uses were `SCHEMA_ATTRIBUTE_INVALID` or `SCHEMA_ATTRIBUTE_VALUE_INVALID` and had no effect; the loader now stores the attribute under its defined name. `schema.unit_classes`, `schema.value_classes`, `schema.attributes` and `schema.properties` find a name in any case (`schema.unit_classes["TIMEUNITS"]`), and their keys keep the spelling of the definition. Unit and unit modifier names stay case-sensitive. No schema in hed-schemas is affected.
- **`unmerged="true"` is reported for a header without `withStandard`** (specification 3.1.4.1): only a partnered library schema has an unmerged form. In a library schema header it is `SCHEMA_LIBRARY_INVALID` (Appendix B, reason o); in a standard schema header, one without `library`, it is `SCHEMA_HEADER_INVALID` (reason c). The value is read without regard to case, and `unmerged="false"` is valid in any header. The released XML file of the standard schema `8.2.0`, in hed-schemas and in `hed/schema/schema_data/`, has `unmerged="True"` and now reports `SCHEMA_HEADER_INVALID`; its MediaWiki file does not have the attribute.
- **A `#` placeholder that is not the only child of its parent, or that has children, is `SCHEMA_PLACEHOLDER_INVALID`** (specification 3.1.4.3; Appendix B, reasons a and b), a new code. It was `SCHEMA_ATTRIBUTE_INVALID`, and it was checked only from the `takesValue`, `unitClass` and `valueClass` attributes: a placeholder with none of them was not checked, one with all three was reported three times, a non-placeholder with one of them (`Angle` in `8.0.0`) was reported as a placeholder with siblings and children, and a second `#` under the same parent, which the loader keeps as one entry, was not reported. A new `check_compliance` check, `placeholders`, checks each placeholder once. `8.0.0` reports two issues fewer.
- **`SCHEMA_PRERELEASE_VERSION_USED` is given for every version that is not released**, whether the version of the schema or of its `withStandard` partner. It was given only for a version later than the newest release, so `lang_1.1.5` had no warning. The released versions are those of the hed-schemas manifest, not of the local cache; the cache is used only when the manifest cannot be read. The message lists them as "Released versions are".
- **A `deprecatedFrom` value must be a released version earlier than the version of the schema**; any other value is `SCHEMA_DEPRECATION_ERROR` (specification 3.1.1.6; Appendix B, reason a). Two results differ. A schema that names its own version, such as `deprecatedFrom=8.5.0` in `8.5.0`, was accepted and is now an error: the value is the last released version in which the element was not deprecated, here `8.4.0`. A released version that was not in the local cache was an error and is now accepted: the released versions are those of the hed-schemas manifest, and the cache is used only when the manifest cannot be read. No schema in hed-schemas is affected.

## Schema loading

- **Three malformed schema files that loaded are now `SCHEMA_LOAD_FAILED`**: an XML file whose root element is not `HED`; an XML element (a node, an attribute, a unit) with no `<name>` element, which gave a tag such as `Event/`; and a MediaWiki file with text between `!# end schema` and the next section, whose tags were dropped.

- **A TSV Unit file without rows is written with its columns in the same order as one with rows**, `hasUnitClass` last.

- **A schema version must be given.** `load_schema_version()` with no version, `None`, `""`, `[]`, an empty entry (`["8.5.0", ""]`, `"8.5.0,"`) or a namespace with no version (`"ts:"`) raises `HedFileError` with `SCHEMA_LOAD_FAILED` and the message "A schema version must be given". Before, it loaded the highest released standard schema in the local cache, so the result depended on the machine and the date, and `[]` raised `TypeError`. A BIDS dataset whose `dataset_description.json` has no `HEDVersion` is no longer validated against that schema: `get_schema_from_description()` returns `None` and `BidsDataset.validate()` reports `SCHEMA_LOAD_FAILED` with the reason the schema could not be loaded (it gave a fixed message before). The `validate_hed_string`, `validate_hed_sidecar` and `validate_hed_tabular` scripts fail on `-sv ""`.

- **Every failure to load a schema raises `HedFileError` with `SCHEMA_LOAD_FAILED`**, the one code the HED specification gives for it: a file, path or URL that cannot be read (was `FILE_NOT_FOUND`, `URL_ERROR`), a schema cache folder that cannot be read (was an uncaught `OSError`, such as `NotADirectoryError` when the folder is a file), an unknown extension or format (`INVALID_EXTENSION`), an empty path, string or dataframe dictionary (`FILE_NOT_FOUND`, `BAD_PARAMETERS`), XML that is not well formed (`CANNOT_PARSE_XML`), JSON that cannot be parsed or is not a schema (`CANNOT_PARSE_JSON`, `INVALID_HED_FORMAT`), an XML element with an empty name (`HED_SCHEMA_NODE_NAME_INVALID`), a MediaWiki or TSV line that cannot be read (`WIKI_DELIMITERS_INVALID`, `WIKI_LINE_START_INVALID`, `WIKI_SEPARATOR_INVALID`, `WIKI_LINE_INVALID`, `GENERIC_ERROR`, `SCHEMA_TAG_TSV_BAD_PARENT`, `INVALID_FILE_FORMAT`), a MediaWiki first line that is not a `HED` header or a header attribute `version`, `library`, `withStandard` or `unmerged` that cannot be read (`SCHEMA_HEADER_INVALID`), and a version, in the header or in a version specification, that is missing or not a semantic version such as `8.5` (`SCHEMA_VERSION_INVALID`). The line errors of a MediaWiki or TSV file keep their row, line and message in `.issues`, each with `SCHEMA_LOAD_FAILED`. A rooted tag not found in the partner stays `SCHEMA_LIBRARY_INVALID`. An unrecognized header attribute still loads and is `SCHEMA_HEADER_INVALID` from `check_compliance`. A MediaWiki line of text inside a section that holds attributes or properties (such as epilogue text left after its separator was deleted) raised `AttributeError`; it is now one of these line errors.

- **A schema file without a section that holds elements or attributes does not load, in any format**: the schema section, unit classes, unit modifiers, value classes, schema attributes and properties (in MediaWiki also the start schema, end schema and end hed markers). A JSON file without one of these keys loaded with the section empty; it now fails to load like the other formats, and the message names the missing keys.

- **Removed exception codes**: `HedExceptions.SCHEMA_VERSION_INVALID`, `WIKI_DELIMITERS_INVALID`, `WIKI_LINE_START_INVALID`, `WIKI_SEPARATOR_INVALID`, `WIKI_LINE_INVALID`, `HED_SCHEMA_NODE_NAME_INVALID`, `SCHEMA_TAG_TSV_BAD_PARENT`, `CANNOT_PARSE_XML`, `INVALID_HED_FORMAT` and `URL_ERROR`; nothing raises them any more. `known_error_codes` no longer lists `SCHEMA_VERSION_INVALID`, the three `WIKI_` codes or `XML_SYNTAX_INVALID`, which the HED specification no longer has.

- **A partner file in `xml_folder` that exists but cannot be loaded falls back to the cache**, as a partner the folder does not have already did.

- **A version specification with an empty namespace name or an empty library name fails to load with `SCHEMA_LOAD_FAILED`.** `[":8.5.0"]` and `["_8.5.0"]` both loaded standard schema 8.5.0 into the default namespace, and `[":lang_1.1.0"]` and `["sc:_8.5.0"]` loaded too. A namespace name is one or more ASCII letters, and a library version is the library name, an underscore and the version. `parse_version_list` raises the same error for an empty namespace name.

- **"Merge group" is now "namespace group"**, the term of the HED specification for the schemas that a version specification lists in one namespace. The `SCHEMA_LOAD_FAILED` messages, docstrings, comments and the user guide use the new term; the function `merge_group` keeps its name. The test fixture folder `tests/data/schema_tests/merge_group_tests/` is now `tests/data/schema_tests/namespace_group_tests/`, and the test class `TestMergeGroups` is now `TestNamespaceGroups`.

- **A name written with different capitalization in two schemas of a namespace group keeps the spelling of the first schema listed, whatever form the schemas are in** (specification 3.1.2.4). A group built on a merged library file kept that file's spelling even when an unmerged library listed before it wrote the name otherwise: with testaux 1.0.0 merged, `['testclash_26.0.0', 'testaux_1.0.0']` kept `auxUnits` and now keeps `AuxUnits`, and tags behave the same way. A merged file is the base of its group only when no unmerged library is listed before it; otherwise the group is built on a copy of the standard partner, as a group of unmerged libraries is.

- **Shared elements are compared with attribute names, and with `unitClass` and `valueClass` values, in any capitalization** (specification 3.1.5). A tag with `unitClass=AuxUnits` in one library and `unitClass=auxUnits` in another failed to load with `SCHEMA_LOAD_FAILED`, "attributes differ".

- **`unmerged="false"` marks a merged file** (specification 3.1.2.2): only `true`, in any capitalization, marks an unmerged file. Any other value made the file load as unmerged, so a merged file with `unmerged="false"` failed with `SCHEMA_LOAD_FAILED` (1409 incompatible elements for testaux 1.0.0).

- **The `inLibrary` mark of a Sources, Prefixes or External annotations row is read in any capitalization** (specification 3.1.5). A row of a merged file marked `InLibrary` was taken for a partner row, so a conflict with another library's row was not reported.

- **Schema attributes and properties defined with other capitalization take effect** (specification 3.1.5). `HedSchemaEntry.attributes` is now an `AttributeDict`, which finds a name in any capitalization; its keys keep the defined spelling. With `SIUnit` defined as `SiUnit`, SI units lost their prefixes (`Distance/3 km` was `UNITS_INVALID`); with `annotationProperty` defined as `AnnotationProperty`, `annotation`, `hedId`, `requireChild`, `rooted` and `takesValue` were inherited; with `inLibrary` defined as `InLibrary`, it was inherited; and with `anyUnits` defined as `AnyUnits`, a placeholder with that unit class took only that class, so `Quantity/3 ms` was `UNITS_INVALID`.

- **Two libraries of a namespace group that give a row of an extra section different contents fail to load** (specification 3.1.2.4; Appendix B, `SCHEMA_LOAD_FAILED` e). A Sources, Prefixes or External annotations row is identified by its key (`source`; `prefix`; `prefix` and `id`); when two library schemas loaded together both have a row with the same key and their other columns differ, `load_schema_version` now raises `SCHEMA_LOAD_FAILED`, with one issue for each such key. Before, both rows were kept. Identical rows are still kept once, `inLibrary` is not compared, and libraries in separate namespaces are not compared. Keys are compared without regard to case, and a library row is also compared with the row of its standard schema partner that has the same key, so a library whose row repeats a partner key with other contents fails to load even alone. The released `lang` `1.1.0` and `score` `2.1.0` repeat partner rows with the same contents and still load together.

- **A standard schema file that writes a reserved tag in other case is loaded with the spelling of `reserved_tags.json`.** With `DELAY` or `DEFINITION` in the file, `(Delay/3 s)` gave no `TEMPORAL_TAG_ERROR` and a nested definition gave `TAG_GROUP_ERROR` instead of `DEFINITION_INVALID`, because the checks of reserved tags compare exact names. A merged library file's copy of the tag takes the spelling from that partner; its own respelling is still reported by `check_compliance`.

- **`inLibrary` lists the libraries that contribute a shared element in the order of the version specification.** A merged file is merged first wherever it is listed, so with an unmerged and a merged library the merged one came first.

- **An attribute written in other case is inherited from a parent finalized after its child.** In a JSON schema loaded with one finalizing pass, such as an unpartnered library, a child listed before its parent did not inherit the parent's attribute written `AUXATTRIBUTE` for `auxAttribute`.

- **`cache_xml_versions()` reads the schema manifest instead of crawling GitHub's REST API, and both discovery functions take `manifest_url`.** With its default arguments `cache_xml_versions()` now finds the released and prerelease versions in hed-schemas' `schema_versions.json`, as `get_available_hed_versions()` already did, and reuses a manifest that `get_available_hed_versions()` fetched within the last 60 seconds; deprecated versions are not downloaded. Its REST crawl, used when the default manifest cannot be read or the deprecated REST arguments are given, now goes through the same listing cache, so it also reuses recent listings and revalidates older ones with their ETags. The new `manifest_url` argument of `cache_xml_versions()` and `get_available_hed_versions()` selects a fork's or mirror's manifest. Schema files are then read from that manifest's own repository, pinned to its `repo_commit`, when it is on `raw.githubusercontent.com`, and relative to `manifest_url` on any other host. If the default manifest cannot be read, the REST crawl of hed-standard is still used; a custom manifest that cannot be read or is unsupported has no such fallback: `cache_xml_versions()` returns -1 and `get_available_hed_versions()` an empty list or dict. `cache_xml_versions()` is annotated `-> int` (it was `-> float`, but returns 0 or -1). ([#1363](https://github.com/hed-standard/hed-python/issues/1363); based on [#1372](https://github.com/hed-standard/hed-python/pull/1372) by @viranovskaya)

- **`load_schema_version()` can download from a fork's or mirror's manifest.** The new `set_manifest_url()` (and `get_manifest_url()`), next to `set_cache_directory()`, sets the `schema_versions.json` manifest that `load_schema_version()` and `get_hed_version_path()` read when a version is not in the cache; before, a version was always looked up in hed-standard's manifest, so a version that exists only in a fork could be loaded only after `cache_xml_versions(manifest_url=...)` had cached it. The manifest set this way is also the default for `cache_xml_versions()` and `get_available_hed_versions()`, whose `manifest_url` now defaults to None, meaning that manifest; an explicit `manifest_url` still overrides it. As with `manifest_url`, a custom manifest has no REST fallback: a version it does not list is not downloaded. Bundled and already-cached versions are used as before. `schema_version_manifest.find_version_info()` takes `manifest_url` and builds the schema URL as `all_version_infos()` does. The hedId registry that `get_library_data()` returns, used by the hedId checks and id assignment, is `library_data.json` in the folder of that manifest; a fork's registry is cached under a name derived from its URL, and when it cannot be read and no copy is cached, neither hed-standard's cached copy nor the copy packaged with hedtools is used. ([#1363](https://github.com/hed-standard/hed-python/issues/1363))

- **The hedId check takes the manifest's answer about previous versions as final.** To find the previous version of a schema, `HedIDValidator` used the local cache whenever the published listing came back empty, so it could not tell "the manifest lists no versions of this library" from "nothing could be read". When the hed-schemas manifest is read, its answer now stands even if empty; the local cache is used only when the manifest cannot be read and the REST crawl finds nothing either. `get_available_hed_versions()` is unchanged and still returns an empty list or dict on failure. ([#1363](https://github.com/hed-standard/hed-python/issues/1363))

- **The GitHub token is sent only to GitHub.** With `HED_GITHUB_TOKEN` or `GITHUB_TOKEN` set, every URL request carried `Authorization: token ...`, so `load_schema("https://other.host/schema.xml")` sent the token to that host. It is now sent only with https requests to `api.github.com` and `raw.githubusercontent.com`, and is not passed on when a request is redirected. Nothing that worked stops working; no interface changes. ([#1363](https://github.com/hed-standard/hed-python/issues/1363))

- **Curly braces in the description of a `.mediawiki` line are read as part of the description.** The line format is `node-name {attributes}[description]`, but the reader took the first `{...}` anywhere on the line as the attribute block, so `'''BaseTag''' [Invalid { character }]` got an attribute named `character` (`SCHEMA_ATTRIBUTE_INVALID`) and the description `}`. A matched pair of braces after the `[` that starts the description now belongs to the description, and the line gives one `SCHEMA_CHARACTER_INVALID` for the `{`. Unmatched or repeated braces on a line are still `WIKI_DELIMITERS_INVALID` (specification Appendix B, reason c).

- **A shared element whose `hedId` differs loads** (specification 3.1.2.4, element compatibility): two libraries of one namespace group that share an element necessarily give it different `hedId` values, and `hedId`, like `inLibrary`, is no longer compared. Such a group failed with `SCHEMA_LOAD_FAILED`.

- **A shared unit must be in the same unit class in each library** (specification 3.1.2.4: the unit class is the parent of a unit): a unit that one library lists in another unit class than a second library of the namespace group is `SCHEMA_LOAD_FAILED`. It loaded, and the unit stayed only in the first class.

- **A partnered library schema that reuses a name of its standard schema partner cannot be loaded** (specification 3.1.2.4, Standard partner; 7.4.1): a tag, unit class (other than one named only to add units), unit, unit modifier, value class or schema attribute with the name of one of the partner's is `SCHEMA_LOAD_FAILED`. It loaded, and `check_compliance` reported `SCHEMA_LIBRARY_INVALID` i. A library that declares a schema property of its partner still loads and is reported by `check_compliance` (`SCHEMA_LIBRARY_INVALID` j).

- **Loading assumes a schema is compliant and loads it even if it is not** (specification 3.1.2.4): these single-schema errors no longer stop the load; the loader records them in the new `HedSchema.load_issues` and `check_compliance` reports them (new check `load_issues`, last in the compliance summary), with the codes they had: a MediaWiki section out of order (`SCHEMA_SECTION_MISSING`), text between the header line and the prologue (`SCHEMA_HEADER_INVALID`; it was also misread as an extras section), a malformed header attribute other than `version`, `library`, `withStandard` and `unmerged` (`SCHEMA_HEADER_INVALID`), an XML `schemaLocation` that is not one namespace and one location (`SCHEMA_HEADER_INVALID`; the value is dropped), an invalid library name, `inLibrary` in an unmerged library (the value is dropped and the library's own name stamped), `rooted` in a standard schema (ignored), `rooted` on a node that is not a root of an unmerged library (the node stays), and `rooted` on a root node of a merged library (all `SCHEMA_LIBRARY_INVALID`). A file that cannot be read into sections and nodes, a missing or invalid version, a malformed `version`, `library`, `withStandard` or `unmerged` header attribute, `withStandard` without `library`, and a `rooted` tag that cannot be placed under its anchor still stop the load.

- Test fixtures: the `mouse_1.0.0` drafts under `tests/data/schema_tests/empty_extras/` renamed their `Report` tag `Report-choice` (standard 8.5.0 has `Action/Perform/Report`), and the derived-default unit class of `tests/schema/util_create_schemas.py` uses `Q` instead of `V`. `tests/data/schema_tests/namespace_group_tests/` gains testaux 1.0.0 and testclash 13.0.0, 20.0.0 and 21.0.0 from hed-tests.

- **A TSV schema with a missing file of its layout fails to load** with `HedFileError` `SCHEMA_LOAD_FAILED` naming the missing files (specification Appendix A.5.1). Before, a missing `Tag`, `ValueClass` or property file loaded as an empty section, and a missing `UnitClass` file raised `AttributeError`. The `Sources`, `Prefixes` and `AnnotationPropertyExternal` files stay optional for standard schemas before 8.4.0 and the libraries partnered with them (Appendix B.3). A file whose last row has fewer columns than its header (a file cut short inside a row) also fails with `SCHEMA_LOAD_FAILED`. ([#1513](https://github.com/hed-standard/hed-python/issues/1513))

- **The description of a MediaWiki Sources, Prefixes or External annotations row may contain commas** (specification Appendix A.2.5.7): the row is split at commas only before `description=`. `description=Definitions, and more.` was cut to `Definitions`, and `description=Definitions, see a=b.` added a column `see a`, which in an unmerged library made loading fail with `KeyError`. A piece before the description that is not `name=value`, as a comma in a `link` value makes, is now `WIKI_DELIMITERS_INVALID` (reason e). ([#1516](https://github.com/hed-standard/hed-python/issues/1516))

- **An unmerged library that adds units to a unit class of its standard partner saves correctly as JSON and TSV.** A library may name a partner unit class only to add units to it. `save_as_json(save_merged=False)` wrote the partner's description, `hedId`, default units and all its units for such a class, and `save_as_dataframes(save_merged=False)` wrote the partner's `hedId`, attributes and description; loading either file failed with `SCHEMA_LOAD_FAILED`. Both now write the class name with only the library's units, as the XML and MediaWiki writers do, and all four formats load back to the schema that was saved. No released library names a partner unit class, so no released file changes.

- **The JSON writer always writes `prologue` and `epilogue`**, empty when the schema has none (specification Appendix A.4.3).

- **The deprecated `schema=` parameter of `load_schema` and `from_string` no longer changes the schema passed in**: it appends to a copy. Passing a schema from `load_schema_version` changed the cached object, so every later `load_schema_version` of that version in the process returned the combined schema. ([#1539](https://github.com/hed-standard/hed-python/issues/1539))

- **A unit modifier from a later library of a namespace group reaches the units** when the group is built on a library file saved in merged form: an SI unit modifier added by the second library was not accepted on SI units (`hugesecond`). ([#1539](https://github.com/hed-standard/hed-python/issues/1539))

- **Malformed schema files fail with `HedFileError`** instead of other exceptions or a silent load: a MediaWiki line with `</nowiki>` but no `<nowiki>` (`WIKI_DELIMITERS_INVALID`, reason c; it loaded), a line holding only asterisks (`WIKI_DELIMITERS_INVALID`; it raised `IndexError`), a unit line before any unit class (`WIKI_LINE_START_INVALID`; `AttributeError`), and an XML `xsi:schemaLocation` without exactly two parts (`SCHEMA_HEADER_INVALID`; `AttributeError`). A line with `<nowiki>` but no `</nowiki>` now gets the unmatched-delimiter message. ([#1539](https://github.com/hed-standard/hed-python/issues/1539))

- **An empty XML `<prologue>` or `<epilogue>` loads as empty text** (it loaded as `None`, and comparing or checking the schema then raised `TypeError`). ([#1539](https://github.com/hed-standard/hed-python/issues/1539))

- **Downloading a schema into a cache folder written with backslashes works** (it raised `FileNotFoundError` on Windows when the folder was set with `os.path.join`). ([#1539](https://github.com/hed-standard/hed-python/issues/1539))

## Specification files

- **The packaged `reserved_tags.json` carries `specificationVersion` and `fileVersion`** (hed-specification #731), refreshed verbatim from hed-specification. Both specification files, `reserved_tags.json` and `character_sets.json`, are now refused with `HedFileError` `INVALID_FILE_FORMAT` when their file version is missing or its major number is not 1; any minor and patch number is accepted (specification Appendix A.6.1). The check lives in the new internal module `hed/validator/util/spec_files.py`. ([#1489](https://github.com/hed-standard/hed-python/issues/1489))
- **Unit plurals come from the specification's `unit_plurals.json`** (specification 3.1.4.4 and A.8), packaged verbatim as `hed/validator/data/unit_plurals.json` and refused like the other two files when its file version major number is not 1. A unit name that the file does not list has no plural, and nothing is derived by a rule. Visible changes: `Quantity/3 degrees-Celsius` is now valid; `degree-Celsiuses`, `degrees Celsius` and, in score `2.0.0` and `2.1.0` and standard `8.3.0` and `8.4.0`, `uVs` are now `UNITS_INVALID`. A new workflow compares the copy with hed-specification `main`. ([#1517](https://github.com/hed-standard/hed-python/issues/1517))
- **The runtime dependency `inflect` is removed**; it formed unit plurals. ([#1517](https://github.com/hed-standard/hed-python/issues/1517))
- **The packaged `character_sets.json` is refreshed** from hed-specification `main`: it drops the set `numeric`, which hedtools did not use.

## Tabular files and sidecars

- **Curly-brace assembly works on a DataFrame whose index does not start at 0**: `TabularInput(df, sidecar)` with an index such as `[5, 7]` assembled `nan` for every row whose annotation referenced another column.
- **Assembling rows no longer changes the input's dataframe**: a categorical column of `TabularInput.dataframe` stayed `category` after `series_a` or `validate`.
- **An empty cell of a DataFrame is a missing value**, stored as `n/a` as in a TSV file; a value column with `""` assembled `Label/` and failed validation.
- **Sidecars are read and written as UTF-8** on every platform (they were read in the system encoding, which garbled non-ASCII text on Windows); so is `dataset_description.json` when looking up a dataset's schema.
- **A sidecar top-level entry that is not an object** (`"note": "some text"`) no longer crashes validation and definition extraction.
- **`BaseInput.shrink_defs` and `expand_defs` work** (they failed with `ModuleNotFoundError`). `TabularInput.reset_column_mapper` accepts a sidecar path, as the constructor does. `Sidecar[column]` returns the column's annotation (it returned an entry without its HED). A nested list given to `DefinitionDict` keeps the issues of every string, and its `TypeError` names the type of the bad item. ([#1535](https://github.com/hed-standard/hed-python/issues/1535))

## BIDS datasets and summaries

- **A sidecar is validated with the definitions it inherits**: `BidsDataset.validate` reported DEF_INVALID for a `Def` in a subject-level sidecar whose definition is in a sidecar above it.
- **A sidecar file that cannot be loaded is listed in `bad_files`** of its file group and of `BidsDataset` (it was skipped without notice); `BidsDataset.bad_files` was always empty. A sidecar whose JSON is not an object raises `HedFileError` (`CANNOT_PARSE_JSON`) instead of `TypeError` or `ValueError`. `BidsDataset.get_summary` works when the dataset has no valid schema.
- **`TabularSummary` counts a file's values as written**: from a file it dropped `n/a` and counted `1` as `1.0`, unlike a summary of the same data in memory. A summary read back with `extract_summary` keeps its categorical limit (the text `"None"` or `"10"` was used as the limit), and `make_combined_dicts` accepts a `FileDictionary`.
- **Event-context generation is a one-way conversion** ([#1509](https://github.com/hed-standard/hed-python/issues/1509)): `HedTagManager.get_hed_objs(include_context=True)` first removes every `Event-context` group already in the annotation, then adds one `(Event-context, (entry, ...))` group with an entry per ongoing process. Each entry is a group of its own (`(Def/Tone, Onset)` gives `(Def/Tone, ...)`, not a bare `Def/Tone`), drops `Onset`, `Duration` and `Delay`, uses `Def` rather than `Def-expand`, and holds the start time as `(Label/Initiation-time, Time-value/1.0 s)`. A process is not in the context of a row at its start or end time, nor of a row joined with an earlier row of the same onset. In a table with an `onset` column no `Onset`, `Offset`, `Inset`, `Duration` or `Delay` tag is left in the result: an `Offset` group is removed, an `Inset` group loses its `Inset` tag (`(Def/PlayMovie, (Blue), Inset)` gives `(Def/PlayMovie, (Blue))`), and a group with `Delay` is placed in a row at its delayed time, added if needed, without `Delay` (`(Delay/1 s, (Sound))` gives `(Sound)`). The rules are in the Tool guide (`docs/tool_guide.md`); the HED specification no longer states how the group is generated. An unmatched `Offset` or an `Onset` without a `Def` anchor raises `HedFileError` instead of `KeyError` or `IndexError`, and `get_hed_objs` works on a table without onsets, whose rows it returns unconverted. **Summaries built on event context change**: type factors and tag counts with context can differ (in the FacePerception test data a condition now counts 199 events, not 200), and tag counts with context now include `Label/Initiation-time` and `Time-value`.
- **Tag counts keep the values of each tag** (`HedTagCounts` lost them on every merge); `HedTypeCount.update` accepts a summary with no events; `EventsChecker.get_error_lines` keeps line 0; `annotation_util.merge_hed_dict` accepts entries without `HED`; the events summary filters `Data-source-type` (it was misspelled). ([#1537](https://github.com/hed-standard/hed-python/issues/1537))

## Deprecations

Scheduled for removal in hedtools 2.0.0.

- The `hed_base_urls`, `hed_library_urls` and `skip_folders` parameters of `cache_xml_versions` and `get_available_hed_versions` (listing schema versions by crawling GitHub's REST API): publish a `schema_versions.json` manifest and pass `manifest_url`. They raise `DeprecationWarning` when given a value other than the default. ([#1363](https://github.com/hed-standard/hed-python/issues/1363))
- The module constants of `hed.schema.hed_cache` that serve only that REST crawl: `DEFAULT_HED_LIST_VERSIONS_URL`, `LIBRARY_HED_URL`, `DEFAULT_URL_LIST`, `DEFAULT_LIBRARY_URL_LIST`, `DEFAULT_SKIP_FOLDERS`, `hedxml_suffix` and `prerelease_suffix`. They were never exported from `hed.schema` and raise no warning. ([#1572](https://github.com/hed-standard/hed-python/issues/1572))

# Release 1.3.0 October 23, 2026

This release implements HED specification 4.0.0 (reserved tags, column names and padded values, tag-extension rules, value-text and character sets, BIDS date-times, compound units) and bundles HED 8.5.0. Many annotations that passed under 1.2.0 now give errors, and tabular validation reports issues differently: read the upgrade notes first. Runtime dependencies and supported Python versions (3.10 and later) are unchanged.

## Upgrade notes

These changes can alter validation results or break code written against 1.2.0.

- **Tabular validation runs in stages and stops at the first stage with an error.** A file's column names are checked first, then its sidecar, then each column's distinct values, then each distinct `HED`-column string, and only then the assembled rows (group-level, onset and temporal checks). Warnings never stop the run. A file whose sidecar has errors now reports only the sidecar's issues, once each, rather than once per row; fix them and run again to see later checks.
- **A bad value is reported once, not once per row.** An issue found in a column value or a `HED`-column string is reported at the first row that holds it, with a new `row_count` key giving the number of rows. Code that counts issues will see much smaller numbers.
- **`SpreadsheetValidator.validate` has a new signature:** `validate(source, sidecar=None, extra_def_dicts=None, name=None, error_handler=None, row_offset=None, validate_sidecar=True)`. The second positional argument is now the sidecar; passing a definition dictionary there raises `TypeError`.
- **New errors for annotations that used to pass.** In particular: a repeated, padded or blank column name and a padded value in an annotated column (`TABULAR_INVALID`); a padded sidecar key (`SIDECAR_INVALID`); an extension term with no letter such as `Item/Blech/3` (`TAG_EXTENSION_INVALID`); `#` after an extension in a sidecar (`PLACEHOLDER_INVALID`); `(Delay/3 s)` without an inner group (`TEMPORAL_TAG_ERROR`); a double quote anywhere in a HED string (`CHARACTER_INVALID`); a date-time that is not a BIDS Datetime or not a real date (`VALUE_INVALID`); unit names in the wrong case such as `Milliseconds` (`UNITS_INVALID`). Details below.
- **`NaN` in a TSV file is a value, not a missing cell.** Only an empty cell and `n/a` are missing. `NaN`, `NA`, `NULL`, `None` and the other pandas default NA strings are now validated like any other value.
- **Column names are used exactly as written.** They are never trimmed, and a sidecar key or column selector must match a column name exactly. A blank column name no longer raises `HedFileError` when the file is loaded; validation reports it as `TABULAR_INVALID`. Text files are read without CSV quoting, so a double quote is an ordinary character.
- **Changed error codes.** `SchemaAttributeErrors.SCHEMA_MISSING_EXTRA_VALUE` is now an alias whose value is the string `"SCHEMA_MISSING_EXTRA"`, so code comparing issue codes to the literal `"SCHEMA_MISSING_EXTRA_VALUE"` must change. The warnings `SCHEMA_ANNOTATION_PREFIX_MISSING`, `SCHEMA_ANNOTATION_EXTERNAL_MISSING` and `SCHEMA_ANNOTATION_SOURCE_MISSING` are replaced by `SCHEMA_ANNOTATION_INVALID`. A tilde is `CHARACTER_INVALID` instead of `TILDES_UNSUPPORTED`. Extending a reserved tag (`Onset/Blah`) is `TAG_EXTENSION_INVALID` instead of `TEMPORAL_TAG_ERROR`. A schema listed twice in one merge group fails with `SCHEMA_LOAD_FAILED` instead of `SCHEMA_LIBRARY_INVALID`.
- **`Sidecar.validate` no longer reports `REQUIRED_TAG_MISSING`**, because a sidecar string is only part of a row. The check runs on the assembled row.
- **Removed functions and data files** are listed under "Removed" below.

## New features

### Schemas

- HED 8.5.0 is bundled, with the libraries score 1.2.0, score 2.2.0 and lang 1.2.0, so they load offline. `load_schema_version()` with no version now loads 8.5.0. The bundled partnered libraries (lang 1.0.0 to 1.2.0, score 1.1.0 to 2.2.0) are stored unmerged, which shrinks the package; they load the same as the merged releases.
- Schema merge groups follow HED specification 3.1.2.4. `load_schema_version` resolves each namespace of a version list as a merge group: all libraries must share one standard partner, an unpartnered library must be alone in its namespace, and the partner standard version may be listed beside its libraries. The rules are checked from the schema headers before any file is parsed, and the standard schema is loaded at most once per group. Libraries in one group may declare the same element if the declarations agree; it carries a comma-separated `inLibrary` value. The merged schema's Sources, Prefixes and External annotations combine every library's rows with the partner's.
- `load_schema` and `from_string` take a new `xml_folder` argument, searched first for the standard partner of an unmerged partnered library.
- `HedSchema.unmerged_libraries`: the libraries in a schema that were loaded from an unmerged file.
- `anyUnits` (HED 8.5.0, `Quantity/#`): the placeholder accepts a unit from any unit class, listed or derived; a listed unit wins over a derived form (`dB` is the decibel). `value_as_default_unit` converts to the default unit of the class that matched.
- `HedTag.default_unit` resolves a `defaultUnits` value that is a derived form of a listed unit (such as `mA` in HED 8.5.0) to the unit it derives from.

### Validation

- Public staged-validation methods on `SpreadsheetValidator`: `validate_column_names`, `validate_column_structure`, `validate_value_column`, `validate_categorical_column`, `validate_padded_values`, `validate_hed_column` (with `full_string=` for callers that never assemble rows) and `validate_assembled`. `SpreadsheetValidator(hed_schema, def_dicts=None)` takes definitions for these calls.
- The `ColumnSource` protocol (`hed.models.column_source`): validation reads a table through `column_names()`, `distinct_values()`, `column_mapper()` and `as_base_input()`, so tables other than files (for example NWB tables through ndx-hed) get the same checks. `BaseInput` implements it; `ListColumnSource` wraps plain lists; `hed.models.distinct_values` builds the value-to-rows map; `check_column_names` applies the column-name rules.
- `BaseInput.validate`, `TabularInput.validate` and `SpreadsheetValidator.validate` take `validate_sidecar=` (skip a sidecar you already validated) and `row_offset=` (`0` reports 0-based data rows; the default is still 1-based file lines counting the header).
- `row_count` on issues; `get_printable_issue_string` and `get_printable_issue_string_html` add `[first of N rows with this value]` when N > 1.
- `HedValidator.run_full_string_checks(hed_string, *, required_tags=True, unique_tags=True)` can skip the row-wide checks when validating part of a row.
- New read-only properties `BaseInput.duplicate_columns`, `BaseInput.padded_columns` and `BaseInput.blank_columns`. Repeated names are read from the raw header, before pandas renames the second copy.
- One character table shared with the specification: `hed/validator/data/character_sets.json`, read by `hed.validator.util.character_sets` (`CharacterSets.load()`, `code_point()`). From standard schema 8.5.0, and in libraries partnered with 8.5.0 or later, a value class's `allowedCharacter` declaration defines its characters; earlier schemas use the file's per-class defaults.
- The `value-text` character set: from standard schema 8.5.0, a textClass value (`Description/#`, `Label/#`, `Parameter-value/#`, ...) may not contain `(`, `)`, `#` or `~` (`CHARACTER_INVALID`).
- `CHARACTER_INVALID` and `VALUE_INVALID` messages name the character, its code point, its index and the allowed set, and the issues carry new `char_set` and `code_point` keys.

### Schema tools

- Schema compliance (`check_compliance`, `hedpy schema validate`):
  - New error `SCHEMA_RESERVED_INVALID`: a standard schema must define the reserved tags with their required attributes, and a reserved tag may have no child other than `#`.
  - New `SCHEMA_LIBRARY_INVALID` reasons: an unmerged partnered library may not declare a Properties section (j); a merged one's must equal its partner's (k); no library element may carry `reserved` (l), define a tag with a reserved name (m), or root a node under a reserved tag (n).
  - A unit already accepted as an SI-modified or plural form of another unit of its class (`uV` beside `V`) is `SCHEMA_DUPLICATE_NODE`, for standard schemas 8.5.0 and later and the libraries partnered with them.
  - Unit class rules: a `#` with more than one `unitClass`, or with a `unitClass` but not `valueClass=numericClass` (8.5.0 and later), is `SCHEMA_ATTRIBUTE_VALUE_INVALID`; `anyUnits` may list no units or `defaultUnits`; one unit string derived by two classes is `SCHEMA_DUPLICATE_NODE`.
- `hed_validate_schemas --require-ids` and `hedpy schema validate --require-ids` list every element without a hedId and fail; `hed_validate_schemas` accepts `.json` schema files; `hedpy schema add-ids` works (it crashed with an argument error in 1.2.0).
- `hedpy schema convert` (`hed_update_schemas`) drops a spreadsheet row whose element is gone from the schema when its hedId is listed under `retired_ids` in hed-schemas `library_data.json`, and never reassigns a retired hedId. New helper `hed.schema.schema_io.hed_id_util.remove_retired_rows`.
- `SchemaComparer`: a removed unit the newer schema still derives is reported as Patch with the derivation (`Unit uV removed from electricPotentialUnits; still derivable as u + V`); for a partnered library, changes are marked with `origin` and the partner's changes are printed in a separate `From the partner standard schema` block; a prologue or epilogue change lists the removed and added lines; `compare_differences` takes `use_markdown=` (default True) and its markdown follows the hed-schemas `PRERELEASE_CHANGES.md` layout.

### Other tools

- `hed.tools.util.data_util.remove_rows_by_value(df, value, column_list=None)` returns a new dataframe without the rows where any of the columns holds `value`, keeping the original index.

## Changed

### Validation rules (HED specification 4.0.0)

- Reserved tags are validated from the `reserved_tags.json` file the specification publishes, for every standard schema from 8.0.0. A reserved tag may not be extended (`Onset/Blah`, `Onset/#`: `TAG_EXTENSION_INVALID`); a `Delay` group needs its inner group (`(Delay/3 s)`: `TEMPORAL_TAG_ERROR`); `Delay` and `Duration` need a value in every schema version (`TAG_REQUIRES_CHILD`); only `#` may follow a definition name (`DEFINITION_INVALID`); a `Def` may not sit at the top level of a `Duration` or `Delay` group (`TEMPORAL_TAG_ERROR`); a `{column}` reference may not appear in a `Definition` or `Event-context` group. A content error in a reserved group carries the reserved tag's own code.
- An extension term must contain at least one letter (3.2.5 rule 6): `Item/Blech/3`, `Item/1-2`, `Item/_` and, from 8.3.0, a non-ASCII term with no letter are `TAG_EXTENSION_INVALID`, reported at the term; `Item/Blech/1red` and `Item/3D-printout` stay valid. The rule applies to every schema version, so `Clock-face/08:30` under a schema before 8.3.0 (where `Clock-face` takes no value) is now an error.
- `#` after an extension (`Item/#`, `Item/Blech/#`) is `PLACEHOLDER_INVALID` in a sidecar too; 1.2.0 accepted it there.
- Tag extensions may contain non-ASCII characters from the `nonascii` set (code 160 and above).
- Date-time values follow the BIDS Datetime format, `YYYY-MM-DDThh:mm:ss[.ffffff][Z|+hh:mm|-hh:mm]`, and the date must exist (`2026-02-31` is `VALUE_INVALID`). 1.2.0 accepted `2026-13-45T99:99:99`.
- A double quote is `CHARACTER_INVALID` anywhere in a HED string. Control characters (codes 0-31 and 127-159) are forbidden in every schema version; other non-ASCII characters such as a no-break space are accepted in text values from 8.3.0.
- A placeholder with no value class (`URL/#`, `DOI/#`, `UUID/#`, ...) is checked against `value-text`, so `DOI/10.1000/abc?x=1` is now valid.
- A definition repeated with identical contents is accepted; different contents are still `DEFINITION_INVALID`.
- `Def-expand` contents are compared without regard to the order of tags and groups.

### Tabular files and sidecars

- `TABULAR_INVALID` is reported for a column name that is repeated, padded (begins or ends with whitespace) or blank, and for a padded value in a column the sidecar annotates with HED. Column-name errors stop validation before the sidecar is checked; each distinct padded value is reported once per column, at the first row that holds it, with its `row_count`. The `HED` and `onset` columns are not checked for padded values.
- `SIDECAR_INVALID` is reported for a padded top-level sidecar key and for a padded key under `"HED"` in a categorical entry.
- Excel header cells and DataFrame column labels are converted to text at load: a whole number becomes `"1"`, and None or NaN becomes `""` (a blank name).
- `BaseInput.assemble` (and `dataframe_a`, `series_a`, `series_filtered`, `EventManager`) raises `HedFileError` (`BAD_COLUMN_NAMES`) for a table with a padded, blank or repeated column name instead of assembling it wrongly.
- A value column referenced by `{column}` is checked in every row, and a value that would break the HED string it is substituted into (`a(b`, `a~b`, `a#b`) is rejected at the value stage.
- In a file with an `onset` column, a `Delay` or `Duration` value that cannot be converted to its default unit is `TEMPORAL_TAG_ERROR`; an invalid `Delay` unit used to raise `TypeError`. Under 8.0.0, whose time units have no conversion factors, a value in seconds is taken as it is. `split_delay_tags` and `TemporalEvent` raise `HedFileError` naming the tag instead of computing a wrong onset.
- Rows with equal onsets keep their file order when a table is sorted by onset, so an issue in rows sharing an onset is reported at the first of them.
- `Sidecar.validate`, `TabularInput.validate` and `SpreadsheetValidator.validate` add a file-name context only when a name is given (`name=""` suppresses it), so callers validating non-file tables can supply their own context.
- `BidsFileGroup` validates each merged sidecar once and skips a data file whose merged sidecar has errors, unless its header has a bad column name; `hedpy validate tabular` no longer validates the sidecar twice. Directories are walked in sorted order on every OS.

### Units

- Unit names are case-sensitive, like symbols and modifiers: `Time-value/5 milliseconds` is valid, while `Milliseconds`, `MS` and `UV` are `UNITS_INVALID`. Unit names may be pluralized; symbols may not.
- Compound SI units (`m-per-s`, `m-per-s^2`, `m^3`, `mol-per-L`) take one SI modifier on each component: `Speed/3 cm-per-us` is now valid, and conversions are computed per component (`mm^3` converts to 1e-9 m^3; 1.2.0 gave 1e-3).
- `HedTag.value_as_default_unit` returns None when the value is not numeric, the unit is not valid, or the unit has no `conversionFactor` (it used to return the bare number).

### Schemas

- Schema writers (MediaWiki, XML, JSON) always write the Sources, Prefixes and External annotations sections, empty when the schema has none.
- The annotation-attribute check uses one warning, `SCHEMA_ANNOTATION_INVALID`, with four reasons, and runs only on standard schemas 8.5.0 and later and the libraries partnered with them. A `dc:source` value may cite a Sources row by a URL under the row's link.
- Two different versions of one schema in a merge group, or a library that is incompatible with another in the group, fail with `SCHEMA_LOAD_FAILED`, one issue per problem; this replaces `SCHEMA_DUPLICATE_NAMES`.
- A library that redeclares a unit class of its partner may only add units to it; a redeclaration with a description is `SCHEMA_LIBRARY_INVALID`.
- An unpartnered library's entries no longer get the `inLibrary` attribute when loaded.
- The library hedId registry (`library_data.json`) is fetched from hed-schemas first, falling back to the cached and packaged copies only when GitHub is unreachable.
- Schema tools write a partnered library's prerelease JSON unmerged; `hed_add_ids` fails with a message when there is no prerelease TSV set; a missing or exhausted hedId range raises `HedFileError` instead of `IndexError`.

### API

- `CharRexValidator` and `UnitValueValidator` take a `hed_schema=` argument; `UnitValueValidator.report_value_errors` is an instance method with `allowed_names=` and `rule_failures=`.

## Bug fixes

- A schema version bundled with hedtools now always loads from the bundled file, and a cache populated by an older hedtools receives the newly bundled schemas (HED 8.5.0, lang 1.2.0, score 1.2.0 and 2.2.0). Before, a stale or prerelease copy left in the cache, such as an 8.5.0 prerelease downloaded with 1.2.0, was loaded instead of the release, and `load_schema_version()` with no version could resolve to an older version. A folder passed as `xml_folder` is still used as it is.
- `conversionFactor` values written with a caret (`10^-15` in HED 8.0.0 to 8.2.0 and score 1.2.0) are read as powers; they were read as `10e-15`, ten times too large (`Duration/1 fs` on 8.2.0 converted to 1e-14 s).
- `TabularSummary` no longer doubles the categorical row and file counts on each update (present since 0.9.0).
- hedtools no longer triggers the pandas 3.1 `Pandas4Warning` deprecations (`inplace=`, filling text into numeric columns in `KeyMap.remap`, adding a column with `.at`) that were printed when validating a table with an `onset` column.
- Loading a JSON file that is not a HED schema raises `HedFileError` (`INVALID_HED_FORMAT`) naming the file, instead of a misleading header error or an `AttributeError`.
- Validators no longer leave a file-name context on a caller's `ErrorHandler` after an early return.
- `get_printable_issue_string(..., add_link=True)` prints the documentation link.
- `SchemaComparer` output is in a stable, sorted order.
- A `CHARACTER_INVALID` in a `Def/` or `Def-expand/` value reports the index within the tag as written.
- A text stream that cannot report its position can be loaded as a tabular input.
- The `INVALID_COLUMN_REF` message no longer ends with a stray quote.

## Deprecations

All are scheduled for removal in hedtools 2.0.0. All except the `SCHEMA_MISSING_EXTRA_VALUE` alias raise `DeprecationWarning` when used.

- The `schema=` parameter of `load_schema` and `from_string` (parsing a file into an existing schema): use a version list in `load_schema_version`.
- `SchemaAttributeErrors.SCHEMA_MISSING_EXTRA_VALUE`: use `SCHEMA_MISSING_EXTRA` (the value is already `"SCHEMA_MISSING_EXTRA"`). It is a plain alias and gives no warning, so search your code for it.
- The `def_dicts=` parameter of `SpreadsheetValidator.validate`: use `extra_def_dicts=`.
- The `value_validators=` parameter of `UnitValueValidator`: it has no effect.
- The `allow_blank_names=` parameter of `BaseInput` and of `ColumnMapper.check_for_mapping_issues`: it is ignored.
- `ColumnMapper.check_for_blank_names`: validation reports blank names as `TABULAR_INVALID`.
- `hed.tools.util.data_util.delete_rows_by_column`: use `remove_rows_by_value`, which returns a new dataframe.

## Removed

- Error codes `SCHEMA_ANNOTATION_PREFIX_MISSING`, `SCHEMA_ANNOTATION_EXTERNAL_MISSING` and `SCHEMA_ANNOTATION_SOURCE_MISSING` (now `SCHEMA_ANNOTATION_INVALID`) and `HedExceptions.SCHEMA_DUPLICATE_NAMES` (now `SCHEMA_LOAD_FAILED`).
- Validation no longer issues `HED_BLANK_COLUMN` (the constant remains defined).
- From `hed.validator.util.class_util`: `is_date_time_value_class`, `is_name_value_class`, `is_numeric_value_class`, `is_text_value_class`, `is_clock_face_time`, `find_invalid_positions`, `UnitValueValidator.validate_value_class_type` and the constants `DATE_TIME_VALUE_CLASS`, `NUMERIC_VALUE_CLASS`, `TEXT_VALUE_CLASS`, `NAME_VALUE_CLASS`, `DIGIT_OR_POUND_EXPRESSION`.
- The `CharValidator` attributes `DEFAULT_ALLOWED_PLACEHOLDER_CHARS`, `TAG_ALLOWED_CHARS`, `INVALID_STRING_CHARS`, `INVALID_STRING_CHARS_PLACEHOLDERS` and `CLASS_REX_FILENAME`; `PANDAS_COLUMN_PREFIX_TO_IGNORE` from `hed.models.column_mapper` and `hed.validator.spreadsheet_validator`.
- Package data files `hed/validator/data/class_regex.json` (replaced by `character_sets.json`) and `reservedTags.json` (replaced by `reserved_tags.json`).
- The `benchmarks/` directory; the benchmark harness lives in [hed-benchmarks](https://github.com/hed-standard/hed-benchmarks).

## Testing

- The specification tests run against hed-tests 54f137e (reserved tags, column names, padded values, extension rules), with no skipped cases.
- The unit tests no longer use the testlib library or vendored copies of released schemas: they load the bundled schemas and the hed-tests test schemas.
- New tests for staged validation, column sources, value-text and character sets, merge groups, reserved tags, the hedId tools, and HED 8.5.0 units; a deprecation registry (`tests/test_deprecations.py`) fails when a scheduled removal is overdue.
- CI adds a job with the minimum supported pandas (2.2.3, Python 3.10).

## Internal and documentation

- Ruff uses the standard rule set plus isort, pyupgrade and pandas-vet PD002 (no `inplace=True`); code reformatted, no behavior change.
- `reserved_tags.json` and `character_sets.json` are verbatim copies of the specification's files; CI workflows fail when they drift.
- The user guide covers staged tabular validation and `row_count`, schema merge groups, and the schema release steps (`--set-ids`, `--require-ids`, `add-ids`).
- Repository layout, contributor and assistant instructions standardized; the documentation chat widget renamed and moved.

# Release 1.2.0 July 18, 2026

## New features

### `get_available_hed_versions()` — list schema versions on GitHub without downloading them

A new public function, `get_available_hed_versions()`, lists the HED schema versions available on GitHub *without* fetching any schema file's actual XML content. It is the live-from-GitHub counterpart to `get_hed_versions()` (which reports only what is already bundled or cached locally, with no network calls) and a far cheaper alternative to `cache_xml_versions()` (which downloads every discovered version's full content). The intended use is populating a version-picker in a UI or web service and then fetching only the one version the user selects via `load_schema_version()`.

```python
from hed.schema import get_available_hed_versions, load_schema_version

choices = get_available_hed_versions()  # ['8.4.0', '8.3.0', ...] — listing calls only
if choices:  # empty if GitHub is unreachable or rate-limited
    schema = load_schema_version(choices[0])  # this is the step that downloads schema content
```

- Exported from `hed/schema/__init__.py` alongside the existing cache functions.
- Supports `library_name=None` (standard schema only, the default), `library_name="all"` (returns a `{library_name: [versions]}` dict), and a specific library name (restricted to that one library's folder). A `check_prerelease` flag optionally includes prerelease folders.
- Degrades gracefully: any URL that can't be reached yields an empty result rather than raising, so it is safe on an unattended user-facing path.

### Repo-level manifest fast path for version discovery

`get_available_hed_versions()` now resolves versions from a single repository-level manifest instead of crawling GitHub's REST API directory listings whenever possible. hed-schemas publishes one `schema_versions.json` at its repository root listing every version (released, prerelease, and deprecated) for the standard schema and each library, with each XML file's git blob SHA. hedtools reads that one file from the raw/CDN host (`raw.githubusercontent.com`) in a single fetch — which is **not** subject to GitHub's REST API rate limit (60 requests/hour unauthenticated, where even conditional 304s count against the cap).

- A new internal module, `hed/schema/schema_version_manifest.py`, parses the manifest. It is deliberately I/O-light and independent of `hed_cache` (the network fetch is performed by the caller via the existing ETag-aware helper), and is not part of the public API.
- The manifest fetch is itself ETag-aware and time-throttled (`cache_time_threshold`, default 60s), so repeated calls cost at most one conditional request per interval — and it reads from the raw/CDN host, which is not metered by GitHub's REST API rate limit.
- Used only for the canonical hed-schemas URLs. Any custom/forked URL set, or any failure (host unreachable, malformed JSON, or an unrecognized `manifest_format_version`), transparently falls through to the REST API crawl below, so behavior is never worse than before.
- Deprecated versions are recorded in the manifest so the static HED schema browser can display them, but hedtools never lists or loads deprecated schemas through this path — matching the REST crawl's skipping of the `deprecated` folder.

### ETag-cached REST API fallback

When the manifest fast path is unavailable (a custom/forked URL set, or any fetch/parse failure), `get_available_hed_versions()` falls back to crawling GitHub's REST API directory listings, backed by a small on-disk cache in `hed/schema/hed_cache.py` with two tiers of throttling so a frequently-polling caller still doesn't trip GitHub's rate limits:

- **Time-based reuse** — a URL checked within `cache_time_threshold` seconds (default 60) is reused with no network call at all.
- **ETag conditional requests** — otherwise a conditional GET (`If-None-Match`) is made; a `304 Not Modified` reuses the stored body and, for authenticated requests, does not count against GitHub's primary rate limit. Results are persisted in a small on-disk metadata file (`available_versions_cache.json`) in the cache folder, holding only directory-listing JSON — never schema content.

Recorded failures are never shielded from retry by a large threshold, so a transient network/rate-limit error is retried within `AVAILABLE_VERSIONS_TIME_THRESHOLD` (60s) rather than being held for the full threshold.

### On-demand single-version download

`get_hed_version_path()` now downloads only the single requested version when it is absent from the local cache, rather than bulk-downloading the entire catalog. A new internal helper, `_download_schema_version()`, resolves the version from the manifest (a single CDN fetch) when possible and otherwise from a REST listing of just the relevant library, then downloads only that one XML file — using SHA comparison so a file whose content is unchanged on GitHub is never re-fetched.

- `cache_xml_versions()` remains the way to pre-populate the entire catalog (e.g. for an offline/air-gapped environment) and now seeds the bundled schemas first, so the cache is usable even if the subsequent GitHub download fails.
- Local lookups (including `get_hed_version_path()`) already consider the bundled schemas that ship with hedtools, so those versions never require a network call.

### `make_url_request()` supports conditional-request headers

`schema_util.make_url_request()` gained an `extra_headers` argument so callers can add headers such as `If-None-Match`. Its docstring now documents that a `304 Not Modified` surfaces as an `HTTPError` the caller must interpret. Existing calls are unaffected (the argument is optional).

## Testing

- Added tests in `tests/schema/test_hed_schema_io.py` covering `get_available_hed_versions()`: listing without downloading, result caching, conditional requests after `force_refresh`, skipping unneeded URLs, graceful degradation on malformed responses and corrupted cache entries, and failure-entry retry despite a large threshold.
- Added a regression test in `tests/validator/test_hed_validator.py` (`test_severity_enum_not_string_github_hedit_161`) confirming that validation issue `severity` is the `ErrorSeverity` enum, not a string — verifying downstream code can correctly filter by `ErrorSeverity.ERROR` (Annotation-Garden/HEDit#161).
- `test_get_hed_versions_includes_bundled_score`: new always-runs (no-network) test in `tests/schema/test_hed_schema_io.py` asserting that the `score` library schemas bundled in `hed/schema/schema_data/` are always locally available via `get_hed_versions()`.
- The new network-dependent tests in `tests/schema/test_hed_schema_io.py` call `self.skipTest()` when GitHub is unreachable or rate-limited rather than failing with an assertion error. `test_get_available_hed_versions_lists_without_downloading` additionally handles the specific case where the library API endpoint is independently rate-limited while the standard-schema endpoint succeeds: it marks `score_available = False` and skips only the score-specific assertions rather than skipping the entire test.
- Added `tests/schema/test_schema_version_manifest.py` covering the manifest module: format-version gating (`is_supported`), the list/dict shapes returned by `available_versions()` (standard schema keyed as `None`, `"all"`, and a single library), prerelease inclusion, `find_version_info()` download-info resolution, and the exclusion of deprecated versions from both listing and loading.
- Added tests in `tests/schema/test_hed_schema_io.py` for the on-demand download path: re-seeding when the cache directory holds only non-schema files, `cache_xml_versions()` seeding bundled schemas when the GitHub download fails, `get_hed_version_path()` fetching only the one requested version, and the `deprecated` folder (both a top-level library folder and a subfolder within `hedxml/`) never being fetched.
- Added a regression guard in `tests/schema/test_schema_validator_hed_id.py` confirming `HedIDValidator._get_previous_version()` draws from the full manifest version list, not just the local cache (`testlib` 2.0.0 → `testlib_1.0.2`).
- Updated the `spec_tests/test_hed_cache.py` auto-download test to use a non-bundled `testlib` version, so it exercises the real on-demand GitHub download and asserts that only the single requested file (not the whole catalog) is fetched.
- Made `spec_tests/test_hed_cache.py::test_cache_again` deterministic: it now stamps a fresh cache timestamp before re-calling `cache_xml_versions()`, so the "throttled, returns -1" assertion no longer flakes when the setup download is rate-limited on an unauthenticated CI runner (the throttle timestamp is written only on a successful refresh).

## Bug fixes

### `HedIDValidator` skipped versions released after the cache was last populated

`HedIDValidator._get_previous_version()` determined a schema's previous version from only the local cache (`get_hed_versions()`), so a version released after the cache was last populated could be silently skipped — a failure that surfaced on a fresh CI runner. It now uses the manifest-based listing (`get_available_hed_versions()`) as the authoritative source, falling back to the local cache when the network is unavailable.

- `hed/schema/schema_validation/hed_id_validator.py`: `_get_previous_version()` prefers the manifest listing and normalizes the standard schema's library name to `None`.

### `get_hed_versions()` re-seeded the cache only when the directory was completely empty

`get_hed_versions()` re-seeded the bundled schemas only when the cache directory listing was entirely empty (`if not hed_files:`), so a directory containing only non-schema files (lock files, the listing-cache JSON, etc.) would return no versions. It now re-seeds whenever no version-matching schema file is present.

- `hed/schema/hed_cache.py`: the guard now checks `version_pattern` matches rather than mere directory non-emptiness, and re-lists the directory after seeding.

### `CacheLock` never acquired its portalocker lock; failed refresh stamped throttle timestamp

`CacheLock.__enter__` constructed a `portalocker.Lock` object but never called `.acquire()`, so every "locked" cache section ran without mutual exclusion and the `LockException` handler was unreachable dead code. `CacheLock.__exit__` also wrote the throttle timestamp unconditionally, so a failed cache refresh (network error, rate limit) blocked all retries for the full threshold period (default 30 minutes) — compounding the offline/HPC impact of any transient failure.

- `hed/schema/hed_cache_lock.py`: added `self.cache_lock.acquire()` after `portalocker.Lock()` so the lock is actually held and `LockException` is reachable; guarded `_write_last_cached_time` with `exc_type is None` so only a successful refresh stamps the throttle; added a defensive `if self.cache_lock is not None:` guard on `release()`.

## Documentation

- Expanded `docs/user_guide.md` with guidance on listing available versions and the lazy-download workflow.
- Updated the `hed.schema` module docstring to document `get_available_hed_versions()` and clarify the trade-offs between it, `get_hed_versions()`, and `cache_xml_versions()`.
- Documented the `HedFileError` (`RequiredColumnsMissing`) raised by `df_to_hed()` in `hed/tools/analysis/annotation_util.py` when required columns are absent (behavior unchanged; docstring now records it).
- Cleaned up `RELEASE_GUIDE.md`: replaced version-specific examples with `<version>`/`<date>` placeholders, removed Black-specific and Copilot-specific references, and corrected `git add .` to `git add <files>`.
- Added `.envrc` (direnv) to `.gitignore` for per-checkout local environment variables such as a GitHub token.

## CI/CD

- Bumped `astral-sh/setup-uv` from 8.2.0 to 8.3.2 across all workflows.
- Bumped `qltysh/qlty-action/coverage` from 2.2.1 to 2.3.0.
- Bumped `lycheeverse/lychee-action` from 2.8.0 to 2.9.0.
- Updated the `spec_tests/hed-schemas` and `spec_tests/hed-tests` submodules to their latest commits.

# Release 1.1.1 July 7, 2026

## Bug fixes

### KeyMap crash under pandas 3.0 with certain hash-key combinations

`KeyMap._remap()` (used by `hed.tools` remap utilities and by `table-remodeler`'s `RemapColumnsOp`) builds a `pandas.Series` from a dict whose keys are Python `hash()` values of row contents. pandas 3.0's `Series._init_dict()` tries to detect an evenly spaced integer range in dict keys by subtracting adjacent keys; when two hash keys have opposite sign and near-maximal magnitude, that subtraction silently overflows `int64`, corrupting the resulting `Index` (collapsing it to length 0) and raising `ValueError: Length of values (N) does not match length of index (0)`. 1.1.0 already addressed the pandas 3.0 breaking changes known at the time, but this code path only surfaces with particular hash-value combinations and wasn't caught by that pass.

- `hed/tools/analysis/key_map.py`: the lookup `Index` is now built explicitly with `dtype="object"`, and the per-row hash `Series` is likewise kept as `dtype=object`, so pandas' numeric range-detection fast path is never invoked for these hash-based lookups.
- Added `tests/tools/analysis/test_key_map.py::test_remap_extreme_magnitude_hash_keys`, which patches `get_row_hash` to force the exact pathological key pair deterministically, plus five other new `KeyMap` tests covering numeric keys as integers, as strings, with `n/a` values, multi-key cascades, and a 100-entry dictionary.

### Missing `inLibrary` attribute on merged library-schema extras

`HedSchema.save_as_dataframes()` unconditionally overwrote its computed output with `self.extras` whenever a schema had extras, even when the caller requested a merged save, discarding the serializer's correctly computed `in_library` values. `merge_extras_dataframes()` could also lose the `in_library` marking on entries duplicated between a library and its standard schema, depending on `drop_duplicates()` ordering. Both are fixed, completing the merged-extras support across all schema formats:

- `hed/schema/hed_schema.py`: the extras override in `save_as_dataframes()` is now skipped when `save_merged=True`, preserving the serializer's own merged output; the internal `in_library` bookkeeping column is stripped before non-merged saves since it is metadata, not schema content.
- `hed/schema/schema_io/df_util.py`: `merge_extras_dataframes()` now explicitly prefers the library version (which carries `in_library`) for entries that exist in both library and standard extras, using an indicator merge to find standard-only rows.
- Updated `df2schema.py`, `json2schema.py`, `xml2schema.py`, `wiki2schema.py`, `schema2json.py`, `schema2xml.py`, `schema2wiki.py`, `schema2df.py`, `schema2base.py`, `base2schema.py`, the `df_constants.py`/`json_constants.py`/`xml_constants.py` constant modules, and `schema_comparer.py` for consistency.
- Added comprehensive round-trip coverage in `tests/schema/test_schema_extras_comprehensive.py` and related schema I/O tests.

### `get_hed_versions()` returned every library for an unrecognized name

`hed_cache.get_hed_versions(library_name=...)` fell through to returning the entire dict of every cached library's versions when given a name that matched nothing. `library_name="all"` now has its own explicit branch, and any other unrecognized name correctly returns `[]`.

## Packaging

- Removed ~28,800 lines of dev/test-only `HED_testlib_*.xml` schemas that were being bundled into the installed `hed/schema/schema_data/` package directory; these are used only by hedtools' own test suite, not real published HED libraries, and had no effect on any documented API.
- Added `typeguard>=4.5.2` as an explicit dependency in `pyproject.toml`.

## Testing

- Six new `KeyMap` pandas-3 regression tests (see above).
- Comprehensive schema-extras round-trip tests across DataFrame, JSON, XML, and MediaWiki formats.
- Loosened an overly strict dtype assertion on the `in_library` column in `test_schema_extras_comprehensive.py` so it tolerates a broader range of pandas versions.
- Test fixtures switched from `testlib_1.0.2` to `testlib_2.1.0` to avoid extra schema-cache network loading during CI.

## CI/CD

- Removed the `claude-code-review.yml` and `claude.yml` GitHub Actions workflows.
- Bumped `actions/checkout` (to 6.0.3, then 7.0.0), `astral-sh/setup-uv` (to 8.1.0, then 8.2.0), and `qltysh/qlty-action` to 2.2.1.
- Bumped `anthropics/claude-code-action` repeatedly from 1.0.104 through 1.0.133.
- Updated `spec_tests/hed-schemas` and `spec_tests/hed-tests` submodules.

# Release 1.1.0 April 19, 2026

## New features

### Search engine performance improvements

`ExpressionAnd`, `ExpressionOr`, and `ExpressionNegation` in `query_expressions.py` now use set-based deduplication instead of O(n²) list scanning, giving a significant speedup for queries that produce many intermediate results. Supporting this, `SearchResult` gains `__eq__` and `__hash__` methods so instances can be stored in sets and dicts. `QueryHandler._expr_has_wildcard()` replaces the fragile `"?" in str(interior)` string check with a proper recursive AST walk, eliminating false positives on queries whose string representations happen to contain a literal `?`.

### `StringQueryHandler` and `schema_lookup` (internal / experimental)

Two new internal modules support schema-free HED search:

- `hed/models/string_search.py` — `StringQueryHandler` subclasses `QueryHandler` and accepts a raw HED string instead of a parsed `HedString`, enabling query evaluation without loading a schema. `StringNode` duck-types `HedGroup`/`HedTag` so that existing `Expression` subclasses evaluate against it without modification.
- `hed/models/schema_lookup.py` — `generate_schema_lookup(schema)` builds a compact `{short_tag: tag_terms}` dict from a loaded schema that can be passed to `StringQueryHandler.search()` to enable ancestor-aware matching on short-form strings. `save_schema_lookup()` / `load_schema_lookup()` persist the table as JSON for offline use.

These modules are not part of the public API and may change in future releases.

### `HedGroup` find-method documentation clarified

Docstrings for `find_tags`, `find_wildcard_tags`, `find_exact_tags`, and `find_tags_with_term` now document the exact comparison property each method uses (`short_base_tag`, `short_tag`, `HedTag.__eq__`, and `tag_terms` respectively) and explain the rationale for that choice.

### Search benchmarks

A new `benchmarks/` directory provides reproducible performance benchmarking tools: `search_benchmark.py` measures throughput across query types and string sizes, `data_generator.py` synthesizes realistic HED strings, and `report.py` generates Markdown and PNG reports. Pre-computed results are stored under `benchmarks/results/` and benchmark figures under `docs/_static/images/`.

### Search documentation

A new `docs/search_details.md` page covers all three HED search implementations (`basic_search`, `QueryHandler`, and `StringQueryHandler`): design trade-offs, query language reference, and measured performance characteristics with benchmark figures.

### Pandas 3.0 compatibility

All pandas 3.0 breaking changes have been addressed, and the pandas version constraint in `pyproject.toml` has been updated from `<3.0.0` to `<4.0.0`:

- **Copy-on-Write (CoW)**: Chained `df[col][mask] = ...` assignments in `df_util.py` replaced with `df.loc[mask, col] = ...` to prevent silent no-ops and the new `ChainedAssignmentError`.
- **`drop()` API**: Removed redundant `axis=1` argument when `columns=` is already specified in `data_util.py` (the two arguments conflict in pandas 3.0).
- **NaN handling in schema loading**: `df2schema.py`, `df_util.py`, and `hed_id_util.py` now check `isinstance(value, str)` before calling string methods such as `.strip()` and `.startswith()`, preventing `AttributeError` when empty cells are `float` NaN rather than `""`.
- **StringDtype in `_merge_dataframes`**: Fillna logic updated in `schema_io/df_util.py` to use `pd.api.types.is_numeric_dtype()` instead of `dtype == "object"`, correctly handling pandas 3.0 `StringDtype` columns.
- **Float64 column FutureWarning**: `assign_hed_ids_section` in `hed_id_util.py` now casts all-NaN hedId columns from `float64` to `object` before assigning string values, eliminating a pandas deprecation warning.
- Added `tests/test_pandas3_compat.py` with 27 targeted tests covering all of the above fixes.

### Filename filter for `extract bids-sidecar`

`hedpy extract bids-sidecar` and the underlying `hed_extract_bids_sidecar` script now accept a `--filter` / `-fl` option. Only files whose name contains the filter string are included in the sidecar extraction. Example:

```bash
hedpy extract bids-sidecar /path/to/dataset --filter sub-01
```

### `BidsFileGroup.get_task_names()`

`BidsFileGroup` now exposes a `get_task_names()` method that returns a sorted list of unique task names (the `xxxx` portion of `task-xxxx` BIDS entities) found across all sidecar and data files in the group.

### `TabularSummary` deduplicates `skip_cols`

`TabularSummary.__init__` now deduplicates the `skip_cols` list using `dict.fromkeys`, preserving order. Passing the same column name more than once no longer produces duplicate entries in `skip_cols` or in the `"Skip columns"` field of the summary metadata output. Functional behaviour (which columns are skipped) is unchanged.

## Documentation

- Removed `{index}` placeholder annotations from `README.md` and `examples/README.md`.

## CI/CD

- Bumped `actions/configure-pages` from 5 to 6.
- Bumped `astral-sh/setup-uv` from v7 to v8.0.0.
- Updated `anthropics/claude-code-action` to v1.0.97.
- Pinned all GitHub Actions steps to full SHA hashes for supply-chain security.
- Updated `spec_tests/hed-examples`, `spec_tests/hed-schemas`, and `spec_tests/hed-tests` submodules.

# Release 1.0.0 March 27, 2026

This is a major release with breaking changes. It removes several subsystems that are no longer part of the core `hedtools` package, completes the schema library-extras support across all schema formats, and cleans up the public API.

## Breaking changes

### Removed remodeling tools

The entire `hed/tools/remodeling/` subsystem (dispatcher, operations, backup manager, and CLI entry points `run_remodel` / `run_remodel_backup` / `run_remodel_restore`) has been removed (issue #1180). Remodeling functionality is now maintained as a separate repository: [table-remodeler](https://github.com/hed-standard/table-remodeler):

### Removed visualization code

`hed/tools/visualization/` (`TagWordCloud`, `word_cloud_util`) and the `wordcloud` dependency have been removed. Visualization is maintained in the separate `hedvis` package in repository [hed-vis](https://github.com/hed-standard/hed-vis)

### Removed ontology utilities

`ontology_util.py` and the associated `create_ontology.py` script have been removed (issue #1177) and are now in the [hed-ontology](https://github.com/hed-standard/hed-ontology) HED ID management is now handled by the new `hed/schema/schema_io/hed_id_util.py` module.

### Removed `sequence_map.py`

`hed/tools/analysis/sequence_map.py` has been moved to the `hedvis` package in the [hed-vis](https://github.com/hed-standard/hed-vis) and is no longer part of `hedtools`.

### Removed `HedLogger`

The `HedLogger` logging class has been removed from `hed/errors/`. Use Python's standard `logging` module instead.

### Removed `check_prerelease` parameter from schema loading API

The `check_prerelease` flag has been removed from all public schema-loading functions (`load_schema_version()`, `load_schema()`, `from_string()`, `from_dataframes()`) and all `SchemaLoader` subclasses. Prerelease schemas are now found automatically whenever they are present in the local cache — no flag is needed.

### `check_warnings` renamed to `check_for_warnings`

`ErrorReporter.check_warnings()` has been renamed to `check_for_warnings()` for API consistency.

### Removed `versionner` dependency

Version management has migrated fully to `setuptools-scm`. The `versionner` tool and its configuration have been removed (issue #1181). `hed/_version.py` continues to be auto-generated — do not edit it manually.

## Schema enhancements

### Library schema extras (`inLibrary`) fully supported across all formats

Extra (non-standard) sections in library schemas, marked with `inLibrary`, now round-trip correctly through all three schema file formats:

- **XML**: `inLibrary` attribute written and read for all extra node types.
- **JSON/DataFrame**: `in_library` column propagated through all extra section tables.
- **MediaWiki**: `inLibrary` tags serialized and parsed in extra sections.

Comprehensive roundtrip test suites have been added for each format.

### Consistent `inLibrary` / `in_library` naming

A naming inconsistency between the XML attribute name (`inLibrary`) and the internal DataFrame column name (`in_library`) has been resolved. All internal representations now use `in_library`; serialization to XML uses `inLibrary` as required by the schema specification.

### Prerelease schemas found automatically

When a requested version is present only in the prerelease cache, it is now loaded without any additional flags. The previous `check_prerelease=True` requirement has been eliminated throughout the stack.

### Prerelease library schemas can use their prerelease standard partner

A prerelease library schema that has `withStandard` set may now load against its matching prerelease standard partner instead of requiring a released standard schema.

### Auto-download missing schemas from GitHub

`get_hed_version_path()` now automatically fetches a schema from GitHub when the requested version is absent from the default local cache directory.

### Default schema version resolved dynamically

The default schema version is derived at runtime from the highest released version in the cache rather than being hardcoded in the source. New schema releases no longer require a code change.

### Consistent line-ending handling

CRLF/LF differences in schema files are now normalized on read and write, preventing spurious diffs and test failures on Windows.

### Fixed empty schema DataFrame sections

Writing a schema to DataFrame format no longer fails when a section (e.g., unit modifiers) is empty.

### Fixed loading of early TSV-format schemas

Schemas stored in older TSV formats that predate the current DataFrame layout now load correctly.

### Removed unverified `omn:` columns from TSV format

Columns prefixed with `omn:` that were written but never populated have been removed from the TSV/DataFrame schema format.

### Schema error vs warning strategy revised

The `ErrorReporter` now distinguishes schema-level errors from warnings more precisely. `check_for_warnings()` (formerly `check_warnings()`) returns only genuine warning-level issues; schema structural errors are always reported as errors regardless of warning-filter settings.

### Schema compliance tests check only latest versions

Spec-test compliance checking has been refactored to validate only the latest released version of each schema, reducing test time and avoiding failures from already-superseded versions.

## Bug fixes

- Fixed a race condition in schema-version auto-detection when multiple processes access the cache simultaneously.
- Fixed duplicate HED ID detection — `check_duplicate_hed_ids()` now correctly tracks already-seen IDs across all schema sections.
- Verified all built-in error messages are unique (no two distinct error codes share the same message text).
- Normalized error message punctuation: sentence-ending periods are followed by one space (was inconsistently one or two).
- Fixed extension capitalization check in schema attribute validation.
- Removed stray debug `print` statements from the schema loading path.

## CI/CD and developer tooling

### Migrated GitHub Actions to `uv`

All CI workflows now use the `astral-sh/setup-uv` action and `uv` for environment creation and package installation. `pip`-based setup has been removed. The `black` formatter has been eliminated; `ruff format` handles all code formatting.

### Updated GitHub Actions versions

- `actions/checkout`: v4 → **v6**
- `astral-sh/setup-uv`: v5 → **v7**
- Added `cache-dependency-glob` to all `setup-uv` steps for correct cache invalidation.

### Replaced `codespell` with `typos`

Spell checking in CI now uses [`typos`](https://github.com/crate-ci/typos). Configuration has been consolidated into `pyproject.toml`; the separate `.codespellrc` file has been removed. The `tests/` directory and generated/binary file types are excluded from spell checking.

### Added Claude Code Review and PR Assistant workflows

Two new GitHub Actions workflows provide automated AI code review on pull requests:

- `claude_code_review.yaml` — posts inline review comments via the `gh` CLI.
- `claude_pr_assistant.yaml` — responds to `/review` commands in PR comments.

Bot-authored PRs are excluded from automated review to prevent feedback loops.

### Added project context files for AI assistants

- `.github/copilot-instructions.md` — VS Code Copilot context (now tracked in the repository).
- `CLAUDE.md` and `.rules/` — Claude Code project context and coding rules.

### Consolidated tool configuration

- Ruff options updated; submodule directories excluded from linting.
- `lychee.toml` updated to use plain URL format (replaced `{meta}` tags removed in newer lychee releases).
- `pyproject.toml` is now the single source of truth for spell-check word lists.

# Release 0.9.0 January 22, 2026

The main purpose of this release is to clean up the CLI for the hedtools and to improve the documentation in preparation for release of 1.0.0, which will be a breaking release.

## Major changes

### Command-line interface (CLI) overhaul

**Complete CLI redesign with Git-Style commands**

- Introduced unified `hedpy` command-line interface with git-style subcommand structure
- Replaced legacy standalone scripts with organized command groups: `validate`, `schema`, `extract`
- Added comprehensive help system with detailed command documentation
- Implemented click-option-group for organized command options

**New commands:**

- `hedpy validate bids-dataset` - BIDS dataset validation
- `hedpy validate string` - HED string validation
- `hedpy validate sidecar` - JSON sidecar validation
- `hedpy validate tabular` - TSV file validation
- `hedpy schema validate` - Schema file validation
- `hedpy schema convert` - Schema format conversion
- `hedpy schema add-ids` - HED ID management
- `hedpy extract bids-sidecar` - Sidecar template extraction
- `hedpy extract tabular-summary` - Tabular file summarization

**Enhanced output options:**

- Multiple output formats: text, json, json_pp (pretty-printed JSON with metadata)
- Configurable error limiting per error type
- File-based and per-error error counting options
- Comprehensive logging configuration with file output support

### Documentation improvements

**Major documentation restructuring**

- Complete rewrite of user guide with comprehensive examples and workflows
- Added detailed Jupyter notebook documentation section
- Created extensive CLI documentation with command examples
- Improved API reference organization with clearer section headers
- Enhanced introduction page with quick start examples
- Added troubleshooting section with common issues and solutions
- Updated the RELEASE_GUIDE to better reflect current release process

**New documentation features:**

- Sidebar quick links for easy navigation
- Custom CSS styling for improved readability
- Dark mode support with proper color theming
- Brand customization with project logo and name
- Better code block formatting and syntax highlighting
- Comprehensive examples for all major workflows

### Jupyter notebook examples

**New example notebooks (examples/ directory)**

- `extract_json_template.ipynb` - Generate JSON sidecar templates
- `find_event_combinations.ipynb` - Find unique value combinations
- `merge_spreadsheet_into_sidecar.ipynb` - Merge edited annotations
- `sidecar_to_spreadsheet.ipynb` - Convert JSON to spreadsheet format
- `summarize_events.ipynb` - Summarize event file contents
- `validate_bids_dataset.ipynb` - Validate BIDS datasets
- `validate_bids_dataset_with_libraries.ipynb` - Validate with library schemas
- `validate_bids_datasets.ipynb` - Batch validate multiple datasets
- `validate_bids_dataset_nondefault. ipynb` - Non-standard validation scenarios

**Notebook infrastructure:**

- Added comprehensive README for notebooks with usage instructions
- Created optional dependencies group for Jupyter support
- Added notebook testing framework for validation

### Core functionality enhancements

**Validation improvements:**

- Enhanced placeholder validation with units (e.g., "# m-per-s^2")
- Fixed unit class validation for placeholders with units
- Improved error reporting with better categorization
- Added support for --no-log option to disable all logging

**TabularSummary Enhancements:**

- Added categorical limit feature to prevent memory issues with high-cardinality columns
- Implemented overflow column tracking for truncated summaries
- Added categorical counts metadata (total values and file counts)
- Improved summary statistics and reporting

**Schema processing:**

- Enhanced schema validation error messages with specification links
- Fixed schema attribute inheritance handling
- Improved JSON schema format support
- Updated conversion factor validation

### Script and utility improvements

**New scripts:**

- `hed/scripts/validate_hed_string.py` - Standalone HED string validation
- `hed/scripts/validate_hed_sidecar.py` - Standalone sidecar validation
- `hed/scripts/validate_hed_tabular.py` - Standalone tabular file validation
- `hed/scripts/extract_tabular_summary.py` - Non-BIDS tabular summarization
- `hed/scripts/script_utils.py` - Shared utility functions for scripts

**Script utilities:**

- Centralized logging setup across all scripts
- Standardized validation result formatting
- Consistent error handling and reporting
- Improved argument parsing with organized option groups

### Dependencies and requirements

**Updated Dependencies:**

- Added `click-option-group>=0.5.0` for CLI option organization
- Updated `wordcloud` from 1.9.4 to 1.9.5
- Updated `black` to >=26.1.0 with Jupyter support
- Added `mdformat>=0.7.0` and `mdformat-myst>=0.1.5` for markdown formatting
- Updated Sphinx and documentation dependencies

**New Optional Dependency Groups:**

- `examples` - Jupyter notebook support (jupyter, notebook, nbformat, ipykernel)
- Updated `docs` group with version constraints
- Enhanced `dev` group with markdown formatting tools

### Testing enhancements

**Schema test data:**

- Added extensive JSON test data for schema validation
- New test files for schema attribute validation
- Tests for conversion factors, HED IDs, unit classes, value classes
- Tests for character validation and deprecation handling
- Tests for library schema attributes

**Test organization:**

- Improved test structure with categorized error cases
- Added common causes and correction strategies to test metadata
- Enhanced test documentation with specification references
- Moved JSON test references from the hed-specification repository to the hed-tests repository

### Documentation files

**Updated documentation:**

- Comprehensive CHANGELOG.md updates
- Enhanced CONTRIBUTING.md with detailed workflows
- Improved README. md with better examples and structure
- Updated RELEASE_GUIDE.md with detailed release procedures

**Configuration files:**

- Added `.lycheeignore` for link checker exclusions
- Added `lychee.toml` for link validation configuration
- Enhanced `.gitignore` with additional patterns
- Updated workflow configurations for GitHub Actions

## GitHub actions and CI/CD

### Workflow updates

**Enhanced CI pipeline:**

- Updated cache actions from v4 to v5 across all workflows
- Changed default branch references from `develop` to `main`
- Renamed and reorganized workflow files (. yml → .yaml)
- Improved Sphinx documentation build workflow

**New workflows:**

- `links. yaml` - Lychee link checker for documentation (weekly schedule)
- `mdformat.yaml` - Markdown formatting validation
- `notebook_tests.yaml` - Jupyter notebook validation
- `ruff.yaml` - Python linting with Ruff

**Workflow improvements:**

- Updated codespell workflow to use main branch
- Enhanced documentation deployment workflow
- Added proper artifact handling for GitHub Pages
- Improved test isolation and parallel execution

## File organization and structure

### Repository structure changes

**Removed:**

- Removed `spec_tests/hed-specification` submodule (replaced with hed-tests)
- Removed remodeling CLI commands (moved to separate repository)

**Added:**

- New `examples/` directory with Jupyter notebooks and README
- New `hed/scripts/script_utils.py` for shared utilities
- New validation scripts for string, sidecar, and tabular files
- New extract script for non-BIDS tabular summaries

**Updated:**

- Moved documentation assets from `docs/assets/` to `docs/_static/`
- Enhanced documentation structure with better organization
- Improved test data organization in spec_tests/

### Code quality and formatting

**Black formatting:**

- Applied Black code formatter across entire codebase
- Updated Black configuration for Python 3.14 support
- Enhanced exclusion patterns for auto-generated files

**Ruff linting:**

- Added comprehensive Ruff configuration
- Implemented linting rules for code quality
- Added automated linting in CI pipeline

**Markdown formatting:**

- Added mdformat for consistent markdown styling
- Configured myst-parser support
- Automated markdown checking in CI

## Bug fixes and minor improvements

### Schema handling

- Fixed MediaWiki → MEDIAWIKI naming consistency
- Improved schema format detection and conversion
- Enhanced schema attribute validation
- Fixed inheritance handling for schema attributes

### Validation

- Fixed unit validation for placeholders with units
- Improved error message clarity and documentation links
- Fixed definition extraction from sidecars
- Enhanced sidecar validation error reporting

### Error reporting

- Updated documentation link format in error messages
- Improved error categorization and grouping
- Added error iteration utility (`iter_errors`)
- Enhanced printable issue formatting

### Miscellaneous

- Fixed various typos and formatting issues
- Improved code comments and docstrings
- Enhanced type hints and error handling
- Cleaned up deprecated code patterns

## Breaking changes

**CLI command changes:**

- Legacy commands are now deprecated (still work but show warnings)
- Recommended migration to new `hedpy` command structure
- Some command-line argument names have changed for consistency

**Python version:**

- Minimum Python version remains 3.10
- Added support for Python 3.14

## Migration guide

### CLI Migration

```bash
# Old (deprecated)
validate_bids /path/to/dataset

# New (recommended)
hedpy validate bids-dataset /path/to/dataset
```

### Script Imports

```python
# Validation functions remain unchanged
from hed import HedString, load_schema_version, BidsDataset

# New utility imports available
from hed.errors import iter_errors
from hed.scripts.script_utils import format_validation_results
```

# Release 0.8.1 December 9, 2025

The primary purpose of this release was to correct the JSON format for HED schemas so that it would accurately distinguish between inherited and non-inherited attributes. The documentation layout was also improved with quick links.

## Highlights

- HED schema JSON export is now cleaner: empty list attributes are omitted instead of written as empty arrays, with stronger tests around inheritance and round-trip behavior.
- Default HED XML schema version bumped to **8.4.0**, so helper functions pick up the latest standard without extra configuration.
- Sphinx docs get a polished Furo theme setup, project logo, sidebar quick links, dark-mode fixes, and a proper GitHub repo icon.
- CI updated to use `actions/checkout@v6` via Dependabot

## What’s Changed

### Schema & JSON I/O

- **Omit empty list attributes in schema JSON** Updated `build_attributes_dict` in `schema2json.py` so list-valued attributes like `suggestedTag`, `relatedTag`, `valueClass`, and `unitClass` are only written when non-empty, instead of always being present as `[]`. This produces a more compact JSON representation and avoids ambiguous “empty list means nothing” cases.

- **Stronger JSON format tests** Refined tests in `test_json_explicit_attributes.py` and `test_schema_format_roundtrip.py` to assert that:

  - Tags without `relatedTag` / `valueClass` / `unitClass` simply do not have those keys in `attributes`.
  - Any list attributes that *are* present must be non-empty.
  - A full 8.4.0 schema is saved as JSON and scanned to ensure no empty list attributes sneak into the output.

- **Schema comparison & round-trip robustness** Extended round-trip tests for JSON schema export/import so that schema comparison is aligned with the new “omit empty lists” behavior and no longer relies on placeholder empty arrays.

- **Default XML schema → 8.4.0** Updated the default XML schema version used by helper utilities to `8.4.0` (from 8.3.0). This ensures `load_schema_version()` and similar functions resolve to the current standard HED schema by default.

### Documentation & Site

- **Furo theme configuration and versioning** Updated `docs/conf.py` to:

  - Set `release = "0.8.0"` for the docs.
  - Use the Furo theme with `html_static_path = ["_static"]`.
  - Register extra assets: `custom.css` and `gh_icon_fix.js`.
  - Attach a project logo via `html_logo`.

- **Sidebar quick links** Added a new `quicklinks.html` sidebar template and wired it into `html_sidebars` so all pages include a “Quick links” section pointing to HED homepage, resources, schema browser, specification, and online tools.

- **Dark-mode & header polish** Extended `custom.css` and the new `gh_icon_fix.js` helper to:

  - Make the sidebar search box readable in dark mode (background, placeholder, and icon colors).
  - Hide the raw “view source” / “edit this page” links in the header.
  - Replace them with a single GitHub icon button that points to the repo root and works in both light and dark themes.

- **Minor formatting clean-ups**\
  Small documentation/test formatting adjustments, including updating tests to load schema version 8.4.0 and aligning text with the new JSON behavior.

### CI / Tooling

- **GitHub Actions: `actions/checkout` v6**\
  Dependabot PR **#1155** updates all workflows to use `actions/checkout@v6` instead of v5, pulling in the latest upstream improvements (including Node.js 24 support and updated credential handling).

# Release 0.8.0 November 18, 2025

- **Unified CLI Interface**: Added `hedpy` command-line tool with git-like subcommand structure.
  - Main command: `hedpy` with subcommands for all HED operations.
  - Subcommands organized by category: `hedpy validate-bids`, `hedpy remodel run`, `hedpy schema validate`, etc.
  - Prevents CLI namespace collisions with other tools (e.g., `validate_bids` → `hedpy validate-bids`).
  - Legacy commands still available for backward compatibility but deprecated.
  - Built with `click` framework for better CLI user experience.
  - Added comprehensive help text: `hedpy --help`, `hedpy COMMAND --help`.
  - **CLI Parameter Fidelity**: All CLI wrapper commands now correctly match original script parameters (38+ parameter fixes across 7 commands).
    - Fixed `validate-bids`: Added missing suffixes, output format, error control, and print options.
    - Fixed `remodel` commands: Corrected argument names, added missing parameters, fixed option conflicts.
    - Fixed `schema` commands: Corrected positional vs option argument structures for add-ids and create-ontology.
    - Added comprehensive test suite (`tests/test_cli_parameter_parity.py`) to verify CLI parameters match original parsers.
- **JSON Schema Format Support**: Added comprehensive JSON format support for HED schemas alongside existing XML, MEDIAWIKI, and TSV formats.
  - Implemented `SchemaLoaderJSON` class for loading JSON schemas (`hed/schema/schema_io/json2schema.py`).
  - Implemented `Schema2JSON` class for exporting schemas to JSON (`hed/schema/schema_io/schema2json.py`).
  - Added JSON constants and key mappings (`hed/schema/schema_io/json_constants.py`).
  - Added `save_as_json()` and `get_as_json_string()` methods to HedSchema class.
  - JSON format uses flat tag structure with hierarchy metadata for easier programmatic access.
  - Separate units section in JSON format for improved AI/tool accessibility.
  - Placeholder structure for takes-value tags with proper attribute inheritance.
  - Full roundtrip validation ensures JSON format produces identical validation results to XML/MEDIAWIKI.
- **New BIDS Sidecar Extraction Tool**: Added `hed_extract_bids_sidecar` command-line script for extracting sidecar templates from BIDS datasets.
  - Configurable value columns and skip columns for flexible template generation.
  - Comprehensive logging support with file output and verbosity control.
  - Integrated with BidsDataset and TabularSummary classes for robust extraction.
- **Schema Validation Enhancements**: Extended schema validation to include JSON format in roundtrip testing.
  - Updated `hed_script_util.py` to validate all 4 schema formats (XML, MEDIAWIKI, TSV, JSON).
  - Updated schema conversion script to automatically generate JSON format alongside other formats.
- **Python Version Requirements**: Minimum Python version raised to 3.10 (dropped 3.9 support).
- **Documentation Improvements**: Added comprehensive Google-style docstrings to all functions in `hed_script_util.py`.
- **Configuration Updates**:
  - Added `status` directory to Black exclude list in `pyproject.toml` for development scripts.
  - Updated matplotlib dependency to 3.10.7.
- **Specification Tests**: Updated hed-specification submodule to latest version for improved test coverage.

# Release 0.7.1 October 13, 2025

- Added official support for Python 3.13 (tested in CI workflows).
- Applied Black code formatter to entire codebase for consistent code style (148 files reformatted).
- Added Black to development dependencies (`pip install -e .[dev]`) and GitHub Actions CI workflow.
- Created `.github/workflows/black.yaml` for automated code formatting checks on all PRs and pushes.
- Migrated from flake8 to ruff for linting and code quality checks (faster, more comprehensive).
- Applied code corrections throughout codebase as suggested by ruff linter.
- Removed `.flake8` configuration file in favor of ruff configuration in pyproject.toml.
- Removed unneeded parameters from validator functions for cleaner API.
- Added TYPE_CHECKING imports to avoid circular import issues in type annotations.
- Changed sentinel value name from `_UNSET` to `_SENTINEL` in bids_dataset.py for clarity.
- Enhanced coverage workflow configuration for improved CI/CD reliability.
  - Changed ci_cov.yaml to only run on main branch (not all branches).
  - Updated Python version from 3.12 to 3.10 for coverage tests.
  - Configured qlty.toml for proper coverage reporting with relative paths.
  - Updated .coveragerc to remove explicit source specification.
- Added `pip install -e .[test]` to all GitHub Actions workflows (ci.yaml, ci_windows.yaml, spec_tests.yaml).
- Enhanced CONTRIBUTING.md with Black and ruff usage guidelines and code quality tools section.
- Updated README.md with "Code Formatting with Black" section including Windows-specific workarounds.
- Updated RELEASE_GUIDE.md to include code quality checks (Black, ruff, codespell) as pre-release step.
- Configured Black in pyproject.toml with 127 character line length matching existing ruff configuration.

# Release 0.7.0 October 2, 2025

- Added comprehensive logging infrastructure with configurable log levels and file output to validation tools.
- Enhanced validate_bids script with improved error reporting and filtering capabilities.
- Added error code counting and filtering by count/file in ErrorHandler.
- Improved validation output formatting with version tracking in JSON output.
- Added comprehensive CONTRIBUTING.md with development guidelines and best practices.
- Enhanced README.md with better documentation structure and examples.
- Improved user guide documentation with clearer installation and usage instructions.
- Fixed typos and improved code documentation throughout the codebase.
- Enhanced Windows compatibility with normalized path handling in tests.
- Updated pyproject.toml with improved metadata and dependencies.

# Release 0.6.0 August 7, 2024

- Added MATLAB integration support with improved function visibility in __init__.py.
- Enhanced ontology creation and validation with better handling of equivalent classes.
- Improved schema scripts with migration from hed-schemas repository.
- Added DataFrame loading/saving optimizations and folder-based operations.
- Enhanced HED ID validation with more robust checks.
- Improved sidecar and tabular input utilities with new helper functions.
- Added support for empty tabular files and whitespace-only files.
- Enhanced annotation utilities for better MATLAB compatibility.
- Improved matplotlib compatibility and updated color map access.
- Fixed various bugs in spreadsheet handling and schema loading.
- Updated dependencies and improved Python 3.7+ compatibility.
- Improved code quality with better type handling and error messages.

# Release 0.5.0

- Added JSON schema specification of remodeling commands.
- Added support for schema that are specified by .tsv files.
- Added support for embedding schema in an ontology.
- Added WordCloud visualizations.
- Added handling of event context and events of temporal extent.

# Release 0.4.0 October 27, 2023

- Refactored the model classes to be based on DataFrame.
- Added additional command line options for remodeling tools.
- Restructured summaries for better reporting.
- Minor refactoring to reduce code complexity.
- Finalized and automated SPEC tests.
- Improvements to GitHub automation -- including adding CodeSpell.
- Improvements to API-Docs.

# Release 0.3.1 July 3, 2023

- Pinned the version of the pydantic and inflect libraries due to conflict.
- Reorganized JSON output of remodeling summaries so that all of consistent form.
- Fixed summarize_hed_tags_op so that tags were correctly categorized for output.
- Minor refactoring to reduce code complexity.
- BaseInput and Sidecar now raise HedFileError if input could not be read.

# Release 0.3.0 June 20, 2023

- Introduction of partnered schema.
- Improved error handling for schema validation.
- Support of Inset tags.
- Support of curly brace notation in sidecars.
- Expanded remodeling functionality.
- Refactoring of models to rely on DataFrames.
- Expanded unit tests in conjunction with specification tests.

# Release 0.2.0 February 14, 2023

- First release of the HED remodeling tools.
- Reorganization of branches to reflect stages of development.
- Updating of schema cache with local copies.
- Improved schema validation and error messages.
- First pass at search and summarization.

# Release 0.1.0 June 20, 2022

- First release on PyPI
