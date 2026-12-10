#![forbid(unsafe_code)]
//! Fleet Command core. The Lean modules under `fsm/FleetCommandFsm` are the source of truth;
//! the Rust step functions must reproduce the golden vectors exactly.

pub mod canonicalviewmodel;
pub mod completedledger;
pub mod decisioncustody;
pub mod dispatchqueue;
pub mod fleetliveness;
pub mod initiativelifecycle;
pub mod initiativeprogress;
pub mod json;
pub mod registry;
pub mod scopedcosthread;
pub mod vectors;
