Repository: $repo
Tests that failed: $failing_tests

Failing CI log (trimmed):
<untrusted_input source="ci_log">
$log
</untrusted_input>

Changes since the last green build:
<untrusted_input source="diff_from_last_green">
$green_diff
</untrusted_input>

The patch under review:
<untrusted_input source="patch">
$patch
</untrusted_input>

The patched files:
<untrusted_input source="patched_files">
$files
</untrusted_input>

The failing tests' source:
<untrusted_input source="tests">
$tests
</untrusted_input>

Answer with JSON in the required schema. `defect` is "none" when you accept.
