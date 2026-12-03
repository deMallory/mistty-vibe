//! Pure logic tests share one integration-test binary.

#[path = "units/layout_fixture.rs"]
mod layout_fixture;
#[path = "units/layout_rounding.rs"]
mod layout_rounding;
#[path = "units/paint_overflow.rs"]
mod paint_overflow;
#[path = "units/paint_style.rs"]
mod paint_style;
#[path = "units/parse_fixture.rs"]
mod parse_fixture;
#[path = "units/parse_reject.rs"]
mod parse_reject;
#[path = "units/parse_review.rs"]
mod parse_review;
