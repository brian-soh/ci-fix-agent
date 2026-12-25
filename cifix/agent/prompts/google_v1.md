Google's Python style guide applies to every line you write (not to lines you leave alone). A checker (its own rules, plus pylint with Google's settings) enforces the mechanical part and sends your change back if it fails:
- 80 characters a line, 4 spaces, no tabs, no semicolons, no backslash continuation, no trailing whitespace.
- Import packages and modules, never functions or classes from them (typing and collections.abc are the exception). Full package paths, one import a line, grouped: __future__, standard library, third party, this repository; sorted inside a group.
- Names: lower_with_under for modules, functions and variables, CapWords for classes, CAPS_WITH_UNDER for constants. Exceptions end in Error. Descriptive names, no unclear abbreviations.
- A public function, method or class has a docstring in """: a one-line summary ending in a period, then a blank line and Args:, Returns: (Yields:) and Raises: sections where the signature doesn't already say it all. Public functions have type annotations; write X | None for a value that can be None.
- No mutable default arguments. No bare except:, and no catching Exception unless you re-raise. No @staticmethod. Compare to None with is. Use `if not x`, not == False or a length comparison. At most one for clause and one filter in a comprehension.
- Resources are opened with `with`. Loggers get a pattern string and arguments, not an f-string. Values in error messages are easy to pick out.
- TODOs look like `# TODO(link-to-bug): explanation`. Comments explain why, not what, in full sentences.
Not checked by the tool, but just as binding: small focused functions, no generality nobody needs yet, and no refactoring mixed into a fix.
Where the guide leaves a choice open, match the file you are editing: its quotes, its docstring style, its naming patterns.
