A CI job failed. These patches all make the tests pass. Pick the best one.

Repository: $repo
Failing commit: $commit
Failing step: $step
Failing tests (from the log): $failing_tests

Trimmed job log (failing step, first error and its traceback):
<untrusted_input source="ci_log">
$log
</untrusted_input>

Diff from the last green commit:
<untrusted_input source="diff_from_last_green">
$diff
</untrusted_input>

Files referenced by the traceback or changed since the last green commit:
<untrusted_input source="files">
$files
</untrusted_input>

The patches:
$patches

Answer with JSON: `evidence` (the inputs that decide it) and `best` (the id of the patch).
