# Security

## Supported versions

Only the newest release of redirect-check-lite gets fixes.

## Report a problem

Please do not open a public issue for a security problem.

Use GitHub's private report form instead:
https://github.com/tidybytetools/redirect-check-lite/security/advisories/new

Tell us what you found and how to make it happen again. We will reply as soon as we can, and we will credit you if you want.

## What this tool does

redirect-check-lite sends web requests (HEAD, then GET if HEAD is refused) to the old URLs in your map and to the places they redirect to. It never sends your data to us and has no accounts, keys or tracking. It does not follow a redirect to anything that is not a web address. It only reads your map file; the only file it writes is the CSV you ask for with `--csv`. It checks the addresses you give it, so only test sites you own or may test. It does not block private or local addresses, because you may want to test a staging site on your own network.
