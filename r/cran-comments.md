## Submission

An update soon after 0.1.1, because an exported function stopped working: since December 2026
data.europa.eu refuses POST requests on its SPARQL service, so every `de_sparql()` call fails
with HTTP 403. It now uses GET. The update also keeps a downloaded file inside the folder the
user named, whatever name the server suggests.

As asked when 0.1.1 was accepted, the Description now says in more detail what the package does,
and explains every acronym, SPARQL included.

## R CMD check results

0 errors | 0 warnings | 1 note

* "Days since last update": see above; the published version's `de_sparql()` does not work.

## Test environments

* local: macOS (aarch64), R 4.5.2 (R CMD check --as-cran)
* GitHub Actions: ubuntu-latest, R release (R CMD check --as-cran)

## Web services and files

* Tests and examples do not need the internet. Tests that call the portal are skipped on CRAN
  (`skip_on_cran()`); examples that call it run only in interactive sessions
  (`@examplesIf interactive()`), because the portal's response time is outside our control.
* Functions write only where the user says: `de_download()` has no default destination, and the
  optional response cache (off unless `de_cache_on()` is called) uses
  `tools::R_user_dir("dataeuropa", "cache")`. Tests and examples write only to `tempdir()`.
