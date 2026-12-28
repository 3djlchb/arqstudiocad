//! What a page of a PDF draws, as it is written: operators and numbers,
//! compressed as they come, since those of a large sheet take tens of
//! megabytes before that.

use std::io::Write as _;

use flate2::Compression;
use flate2::write::ZlibEncoder;

/// How much is gathered before it is compressed.
const GATHERED: usize = 1 << 16;

/// The operators of a page.
pub(crate) struct Content {
    plain: Vec<u8>,
    packed: ZlibEncoder<Vec<u8>>,
}

impl Content {
    pub(crate) fn new() -> Self {
        Self {
            plain: Vec::with_capacity(GATHERED + 256),
            packed: ZlibEncoder::new(Vec::new(), Compression::default()),
        }
    }

    /// A number, to a thousandth of a point: a thirtieth of a hair's width.
    pub(crate) fn number(&mut self, value: f64) {
        self.decimals(value, 3);
    }

    /// A number from 0 to 1, to a part in 100,000.
    pub(crate) fn part(&mut self, value: f64) {
        self.decimals(value, 5);
    }

    fn decimals(&mut self, value: f64, places: usize) {
        // What is out of a reader's numbers is clipped long before; this is
        // so that nothing writes what is not a number.
        let value = if value.is_finite() {
            value.clamp(-1e9, 1e9)
        } else {
            0.0
        };
        let whole = (value * 10f64.powi(places as i32)).round() as i64;
        if whole < 0 {
            self.plain.push(b'-');
        }
        let unit = 10u64.pow(places as u32);
        let (above, mut below) = (whole.unsigned_abs() / unit, whole.unsigned_abs() % unit);
        let mut digits = [0u8; 20];
        let mut at = digits.len();
        let mut rest = above;
        while rest > 0 || at == digits.len() {
            at -= 1;
            digits[at] = b'0' + (rest % 10) as u8;
            rest /= 10;
        }
        self.plain.extend_from_slice(&digits[at..]);
        if below > 0 {
            self.plain.push(b'.');
            let mut unit = unit / 10;
            while below > 0 {
                self.plain.push(b'0' + (below / unit) as u8);
                below %= unit;
                unit = (unit / 10).max(1);
            }
        }
        self.plain.push(b' ');
    }

    pub(crate) fn point(&mut self, [x, y]: [f64; 2]) {
        self.number(x);
        self.number(y);
    }

    /// Ends an operation: `name` is its operator.
    pub(crate) fn op(&mut self, name: &str) {
        self.plain.extend_from_slice(name.as_bytes());
        self.plain.push(b'\n');
        if self.plain.len() >= GATHERED {
            self.pack();
        }
    }

    fn pack(&mut self) {
        // Into memory: it cannot fail.
        let _ = self.packed.write_all(&self.plain);
        self.plain.clear();
    }

    /// All of it, compressed.
    pub(crate) fn finish(mut self) -> Vec<u8> {
        self.pack();
        self.packed.finish().unwrap_or_default()
    }
}

#[cfg(test)]
#[path = "content_tests.rs"]
mod tests;
