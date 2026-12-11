# Fleet Command Rust lint

Rust is not compiled in this sandbox (no cargo). `tests/switchboard/test_fcmd_rust_lint.py` is a static
lint written in Python: a small tokenizer (line and nested block comments, strings with escapes, raw
strings, char literals versus lifetimes) and seven rules. It exists because a string continuation
(a backslash before a newline) silently strips the leading spaces of the next line, which made a
golden wrong in `tests/thread_panel.rs`.

| Rule | Checks |
|------|--------|
| R1 | a string continuation whose next line starts with a space or tab (use `\x20`) |
| R2 | braces, parens and brackets balance outside strings and comments |
| R3 | each `pub mod x;` in `src/lib.rs` has a file, and each `src/*.rs` is declared |
| R4 | `use` and expression paths into the three workspace crates name a `pub` item |
| R5 | no duplicate `#[test] fn` per file; `tests/*.rs` use only declared crates |
| R6 | `path =` dependencies and workspace members exist; the detached GUI crate is not a member |
| R7 | report only: `unwrap`, `expect`, `panic!`, `todo!` outside `#[cfg(test)]` modules |

Every rule has bad and good in-memory snippets in the test class, so the lint itself is proven.

## Result on the landed code

R1 to R6 found nothing on the landed code, so no Rust file was changed.

R7 (asserted zero by the test), counts per `src` file outside `#[cfg(test)]` modules (unwrap, expect, panic, todo): every
file of the three workspace crates and the GUI crate has 0 of each. All calls found by a plain
search sit inside test modules.
