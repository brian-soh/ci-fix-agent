Your patch passes the tests that were run. An independent reviewer objects to it ($defect), and a script confirms the objection: its assertion fails on your patched code.

<untrusted_tool_output tool="review">
$evidence
</untrusted_tool_output>

The script:
<untrusted_tool_output tool="script">
$script
</untrusted_tool_output>

Its output with your patch:
<untrusted_tool_output tool="output">
$output
</untrusted_tool_output>

$meaning

Check that the script asks for the right behavior, then do one of these:
- It does: correct the patch so that the failing tests and this script both pass, and call submit_patch again. $remaining attempt(s) left.
- It shows that the right correction is not a source change: call decline_fix.
- It asks for something the project doesn't promise: call submit_patch with the patch unchanged to keep it.
