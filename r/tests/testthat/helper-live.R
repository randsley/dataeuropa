# A publisher's server that cannot be reached says nothing about this package. One plain request:
# an open port is not enough, because a server can accept the connection and then stall. An HTTP
# error status is an answer, and does not skip.
skip_if_host_down <- function(url) {
  req <- httr2::request(url) |>
    httr2::req_method("HEAD") |>
    httr2::req_timeout(30) |>
    httr2::req_error(is_error = function(r) FALSE)
  tryCatch(httr2::req_perform(req), httr2_failure = function(e) {
    skip(paste("publisher's server unreachable:", httr2::url_parse(url)$hostname))
  })
}
