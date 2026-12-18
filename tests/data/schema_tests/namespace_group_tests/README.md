# Namespace group test schemas

Test-only library schemas for the schema namespace-group tests
(`tests/schema/test_schema_merge.py`), copied from hed-tests
`json_test_data/test_schemas/<library>/hedxml_unmerged/` at hed-tests commit
ccfb308. The libraries are in UNMERGED form and use the cache-convention file
names. testaux 1.0.0 and testclash 13.0.0, 20.0.0 and 21.0.0 were copied later, at hed-tests commit
57ab7c2 (merged as 415f181), which added testclash 20.0.0 and 21.0.0 (shared unit in another unit class;
shared element with a hedId). testaux 1.2.0 and testclash 22.0.0 to 25.0.0, which carry rows of the Sources,
Prefixes and External annotations sections (identical rows, then one conflicting row each), were copied with the
hed-tests change that added them. testclash 26.0.0, which writes testaux's unit class auxUnits as AuxUnits, was
copied at hed-tests commit 84e8ee5 for `tests/schema/test_schema_name_case.py`. Their partner standards (8.4.0 and 8.5.0) are not copied here: the tests
build a temporary `xml_folder` from this folder plus the copies bundled with
hedtools in `hed/schema/schema_data/` (`make_xml_folder` in
`tests/schema/schema_test_helpers.py`), so loading stays hermetic. When
re-copying from hed-tests, do not copy its `HED8.*.xml` standards back in. See the hed-tests README in that folder for what each
library version probes; the `.mediawiki` sources there are the source of
truth and are regenerated with `src/scripts/convert_test_schemas.py`.
