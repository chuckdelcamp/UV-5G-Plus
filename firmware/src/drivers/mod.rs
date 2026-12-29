#[cfg(not(feature = "at1846s"))]
pub mod fd6818b;
/// UV-5G Plus / GM-5RH board (5RHL): AT1846S, compiled under the same name.
#[cfg(feature = "at1846s")]
#[path = "at1846s.rs"]
pub mod fd6818b;
pub mod norflash;
pub mod rda5807;
pub mod st7735;
