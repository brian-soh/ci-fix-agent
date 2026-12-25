A CI job failed. Its cause was diagnosed; write the fix.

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

Diagnosis from the step before (check it against the code):
$diagnosis

$failed

Files and searches the diagnosis asked for:
<untrusted_input source="files">
$files
</untrusted_input>

Answer with JSON in the required schema.
