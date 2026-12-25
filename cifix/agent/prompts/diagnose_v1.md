A CI job failed. Find the root cause.

Repository: $repo
Failing commit: $commit
Failing step: $step
Failing tests (from the log): $failing_tests
Patch attempts available: $attempts

Trimmed job log (failing step, first error and its traceback):
<untrusted_input source="ci_log">
$log
</untrusted_input>

Repository root:
<untrusted_input source="repo_listing">
$listing
</untrusted_input>

Investigate as needed (view_diff shows what changed since the last green commit), then call submit_diagnosis.
