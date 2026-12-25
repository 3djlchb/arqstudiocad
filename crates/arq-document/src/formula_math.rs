//! The functions of a table's formulas that work with numbers, amounts of
//! money and units (ADR 0069 D7).

use crate::formula_functions::{Args, look_of, whole};
use crate::formula_value::{Given, Look, Value, Wrong, added, text};

/// `number` without the noise of its last figures.
pub(crate) fn steady(number: f64) -> f64 {
    format!("{number:.14e}").parse().unwrap_or(number)
}

pub(crate) fn sum(numbers: &[(f64, Look)]) -> Given {
    let sum = numbers
        .iter()
        .fold(0.0, |all, (number, _)| added(all, *number));
    Ok(Value::Number(sum, look_of(numbers)))
}

pub(crate) fn product(args: &Args<'_>) -> Given {
    let numbers = args.numbers(0)?;
    let all = numbers.iter().fold((1.0, Look::Plain), |all, (n, look)| {
        (all.0 * n, all.1.times(*look, false))
    });
    let (number, look) = if numbers.is_empty() {
        (0.0, Look::Plain)
    } else {
        all
    };
    Ok(Value::Number(number, look))
}

pub(crate) fn abs(args: &Args<'_>) -> Given {
    let (number, look) = args.value(0)?.with_look()?;
    Ok(Value::Number(number.abs(), look))
}

/// What `of` makes of the angle or the number given; what is only noise
/// beside 1 is nothing.
pub(crate) fn of_angle(args: &Args<'_>, of: fn(f64) -> f64) -> Given {
    let number = of(args.number(0)?);
    Ok(Value::from(if number.abs() < 1e-15 { 0.0 } else { number }))
}

/// Where a number goes that is between two.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum Round {
    Near,
    /// Away from zero.
    Up,
    /// To zero.
    Down,
}

/// `number` with as many decimals as it says, or in tens when it is less than
/// none.
pub(crate) fn round(number: f64, decimals: i64, how: Round) -> f64 {
    // None of its figures is further.
    let far = decimals.clamp(-308, 308) as i32;
    let step = 10_f64.powi(far.abs());
    let scaled = number.abs();
    let scaled = steady(if far < 0 {
        scaled / step
    } else {
        scaled * step
    });
    if !scaled.is_finite() {
        return number;
    }
    let units = match how {
        Round::Near => (scaled + 0.5).floor(),
        Round::Up => scaled.ceil(),
        Round::Down => scaled.floor(),
    };
    let rounded = if far < 0 { units * step } else { units / step };
    rounded.copysign(number)
}

pub(crate) fn rounded(number: f64, decimals: i64, how: Round) -> Given {
    Ok(Value::from(round(number, decimals, how)))
}

pub(crate) fn mround(args: &Args<'_>) -> Given {
    let (number, step) = (args.number(0)?, args.number(1)?);
    if number == 0.0 || step == 0.0 {
        return Ok(Value::from(0.0));
    }
    if (number < 0.0) != (step < 0.0) {
        return Err(Wrong);
    }
    Ok(Value::from(steady(
        (steady(number / step) + 0.5).floor() * step,
    )))
}

pub(crate) fn modulo(args: &Args<'_>) -> Given {
    let (number, by) = (args.number(0)?, args.number(1)?);
    if by == 0.0 {
        return Err(Wrong);
    }
    let times = steady(number / by).floor();
    Ok(Value::from(added(number, -by * times)))
}

pub(crate) fn quotient(args: &Args<'_>) -> Given {
    Ok(Value::from(
        steady(args.number(0)? / args.number(1)?).trunc(),
    ))
}

pub(crate) fn power(args: &Args<'_>) -> Given {
    let (number, power) = (args.number(0)?, args.number(1)?);
    if number == 0.0 && power == 0.0 {
        return Err(Wrong);
    }
    Ok(Value::from(number.powf(power)))
}

pub(crate) fn log(args: &Args<'_>) -> Given {
    let (number, base) = (args.number(0)?, args.number_or(1, 10.0)?);
    if number <= 0.0 || base <= 0.0 {
        return Err(Wrong);
    }
    Ok(Value::from(steady(number.ln() / base.ln())))
}

/// A loan or some savings: the interest of each period, how many there are,
/// what is paid in each, what it is worth now and at the end, and whether
/// each payment is made as its period begins.
#[derive(Clone, Copy)]
struct Payments {
    rate: f64,
    periods: f64,
    payment: f64,
    now: f64,
    end: f64,
    first: bool,
}

impl Payments {
    /// How much one is worth after `periods`.
    fn growth(&self, periods: f64) -> f64 {
        (periods * self.rate.ln_1p()).exp()
    }

    /// How much one paid in each of `periods` is worth after them.
    fn gathered(&self, periods: f64) -> f64 {
        if self.rate == 0.0 {
            return periods;
        }
        let grown = (periods * self.rate.ln_1p()).exp_m1() / self.rate;
        grown * self.early()
    }

    /// How much more each payment is worth for being made early.
    fn early(&self) -> f64 {
        if self.first { 1.0 + self.rate } else { 1.0 }
    }

    fn sound(self) -> Result<Self, Wrong> {
        (self.rate > -1.0).then_some(self).ok_or(Wrong)
    }

    /// What is paid in each period.
    fn each(&self) -> f64 {
        let worth = self.now * self.growth(self.periods) + self.end;
        -worth / self.gathered(self.periods)
    }

    /// What it is worth after `periods`.
    fn after(&self, periods: f64) -> f64 {
        -(self.now * self.growth(periods) + self.payment * self.gathered(periods))
    }

    /// The part of the payment `at` that is interest.
    fn interest(&self, at: f64) -> Result<f64, Wrong> {
        if at < 1.0 || at >= self.periods + 1.0 {
            return Err(Wrong);
        }
        if self.first && at < 2.0 {
            return Ok(0.0);
        }
        let own = Self {
            payment: self.each(),
            ..*self
        };
        Ok(own.after(at - 1.0) * self.rate / self.early())
    }
}

fn cents(number: f64) -> Given {
    Ok(Value::Number(number, Look::Cents))
}

/// The amount at `end` and when payments are made, after it.
fn terms(args: &Args<'_>, end: usize) -> Result<(f64, bool), Wrong> {
    Ok((
        args.number_or(end, 0.0)?,
        args.number_or(end + 1, 0.0)? != 0.0,
    ))
}

/// Those whose rate, number of periods and worth now are given from `from`
/// on.
fn loan(args: &Args<'_>, rate: usize, periods: usize) -> Result<Payments, Wrong> {
    let (end, first) = terms(args, periods + 2)?;
    Payments {
        rate: args.number(rate)?,
        periods: args.number(periods)?,
        payment: 0.0,
        now: args.number(periods + 1)?,
        end,
        first,
    }
    .sound()
}

pub(crate) fn pmt(args: &Args<'_>) -> Given {
    cents(loan(args, 0, 1)?.each())
}

pub(crate) fn ipmt(args: &Args<'_>) -> Given {
    cents(loan(args, 0, 2)?.interest(args.number(1)?)?)
}

pub(crate) fn ppmt(args: &Args<'_>) -> Given {
    let loan = loan(args, 0, 2)?;
    cents(loan.each() - loan.interest(args.number(1)?)?)
}

pub(crate) fn fv(args: &Args<'_>) -> Given {
    let (now, first) = terms(args, 3)?;
    let payments = Payments {
        rate: args.number(0)?,
        periods: args.number(1)?,
        payment: args.number(2)?,
        now,
        end: 0.0,
        first,
    }
    .sound()?;
    cents(payments.after(payments.periods))
}

pub(crate) fn pv(args: &Args<'_>) -> Given {
    let (end, first) = terms(args, 3)?;
    let payments = Payments {
        rate: args.number(0)?,
        periods: args.number(1)?,
        payment: args.number(2)?,
        now: 0.0,
        end,
        first,
    }
    .sound()?;
    let worth = payments.payment * payments.gathered(payments.periods) + end;
    cents(-worth / payments.growth(payments.periods))
}

pub(crate) fn nper(args: &Args<'_>) -> Given {
    let (rate, payment, now) = (args.number(0)?, args.number(1)?, args.number(2)?);
    let (end, first) = terms(args, 3)?;
    if rate == 0.0 {
        return cents(-(now + end) / payment);
    }
    let payment = if first {
        payment * (1.0 + rate)
    } else {
        payment
    };
    cents(((payment - end * rate) / (payment + now * rate)).ln() / rate.ln_1p())
}

/// The interest nearest to 10 % that makes `of` nothing, as Excel begins at
/// that one.
fn solved(of: impl Fn(f64) -> f64) -> Given {
    const STEP: f64 = 0.01;
    // From -99 % to 1,000 %.
    let steps = |up: bool| if up { 990 } else { 109 };
    let mut ends = [(0.1, of(0.1)); 2];
    for step in 1..=990 {
        for (end, up) in ends.iter_mut().zip([true, false]) {
            if step > steps(up) {
                continue;
            }
            let far = f64::from(step) * STEP;
            let next = if up { 0.1 + far } else { 0.1 - far };
            let (a, b) = (*end, (next, of(next)));
            *end = b;
            if a.1 == 0.0 {
                return Ok(Value::Number(a.0, Look::Interest));
            }
            if a.1.is_finite() && b.1.is_finite() && (a.1 < 0.0) != (b.1 < 0.0) {
                return Ok(Value::Number(halved(&of, a, b.0), Look::Interest));
            }
        }
    }
    Err(Wrong)
}

/// Where `of` is nothing between `a`, with what it gives, and `b`.
fn halved(of: impl Fn(f64) -> f64, a: (f64, f64), b: f64) -> f64 {
    let ((mut a, at_a), mut b) = (a, b);
    for _ in 0..100 {
        let half = f64::midpoint(a, b);
        if (of(half) < 0.0) == (at_a < 0.0) {
            a = half;
        } else {
            b = half;
        }
    }
    let found = f64::midpoint(a, b);
    // None at all, with the noise of the halves.
    if found.abs() < 1e-15 { 0.0 } else { found }
}

pub(crate) fn rate(args: &Args<'_>) -> Given {
    let (periods, payment, now) = (args.number(0)?, args.number(1)?, args.number(2)?);
    let (end, first) = terms(args, 3)?;
    if periods <= 0.0 {
        return Err(Wrong);
    }
    solved(|rate| {
        let payments = Payments {
            rate,
            periods,
            payment,
            now,
            end,
            first,
        };
        // As it is worth now, for large numbers of periods not to grow away.
        now + (payment * payments.gathered(periods) + end) / payments.growth(periods)
    })
}

/// What `amounts`, one at the end of each period from `from` on, are worth.
fn worth(amounts: &[(f64, Look)], rate: f64, from: i32) -> f64 {
    let each = amounts.iter().zip(from..);
    each.map(|((amount, _), period)| amount / (1.0 + rate).powi(period))
        .sum()
}

pub(crate) fn npv(args: &Args<'_>) -> Given {
    let rate = args.number(0)?;
    cents(worth(&args.numbers(1)?, rate, 1))
}

pub(crate) fn irr(args: &Args<'_>) -> Given {
    let amounts = args.numbers(0)?;
    let any = |is: fn(&f64) -> bool| amounts.iter().any(|(amount, _)| is(amount));
    if !any(|amount| *amount > 0.0) || !any(|amount| *amount < 0.0) {
        return Err(Wrong);
    }
    solved(|rate| worth(&amounts, rate, 0))
}

pub(crate) fn sln(args: &Args<'_>) -> Given {
    cents((args.number(0)? - args.number(1)?) / args.number(2)?)
}

/// An interest and how many times a year it is added.
fn yearly(args: &Args<'_>) -> Result<(f64, f64), Wrong> {
    let (interest, times) = (args.number(0)?, args.whole(1)? as f64);
    (interest > 0.0 && times >= 1.0)
        .then_some((interest, times))
        .ok_or(Wrong)
}

pub(crate) fn effect(args: &Args<'_>) -> Given {
    let (interest, times) = yearly(args)?;
    let number = (times * (interest / times).ln_1p()).exp_m1();
    Ok(Value::Number(number, Look::Interest))
}

pub(crate) fn nominal(args: &Args<'_>) -> Given {
    let (interest, times) = yearly(args)?;
    let number = times * (interest.ln_1p() / times).exp_m1();
    Ok(Value::Number(number, Look::Interest))
}

/// What a unit measures.
#[derive(Clone, Copy, PartialEq)]
enum Measure {
    Length,
    Area,
    Volume,
    Mass,
    Heat,
}

/// The units, by Excel's names, with how many of the first ones of their kind
/// each is, and how far its zero is from theirs.
const UNITS: [(&str, Measure, f64, f64); 23] = [
    ("m", Measure::Length, 1.0, 0.0),
    ("cm", Measure::Length, 0.01, 0.0),
    ("mm", Measure::Length, 0.001, 0.0),
    ("km", Measure::Length, 1_000.0, 0.0),
    ("in", Measure::Length, 0.0254, 0.0),
    ("ft", Measure::Length, 0.3048, 0.0),
    ("yd", Measure::Length, 0.9144, 0.0),
    ("mi", Measure::Length, 1_609.344, 0.0),
    ("m2", Measure::Area, 1.0, 0.0),
    ("ft2", Measure::Area, 0.092_903_04, 0.0),
    ("in2", Measure::Area, 0.000_645_16, 0.0),
    ("ha", Measure::Area, 10_000.0, 0.0),
    ("m3", Measure::Volume, 1.0, 0.0),
    ("l", Measure::Volume, 0.001, 0.0),
    ("L", Measure::Volume, 0.001, 0.0),
    ("ft3", Measure::Volume, 0.028_316_846_592, 0.0),
    ("gal", Measure::Volume, 0.003_785_411_784, 0.0),
    ("g", Measure::Mass, 0.001, 0.0),
    ("kg", Measure::Mass, 1.0, 0.0),
    ("lbm", Measure::Mass, 0.453_592_37, 0.0),
    ("K", Measure::Heat, 1.0, 0.0),
    ("C", Measure::Heat, 1.0, 273.15),
    ("F", Measure::Heat, 5.0 / 9.0, 459.67 * 5.0 / 9.0),
];

pub(crate) fn convert(args: &Args<'_>) -> Given {
    let unit = |at: usize| {
        let name = args.text(at)?;
        let found = UNITS.iter().find(|(own, ..)| *own == name);
        found.ok_or(Wrong)
    };
    let number = args.number(0)?;
    let ((_, of, from, zero), (_, other, to, other_zero)) = (unit(1)?, unit(2)?);
    if of != other {
        return Err(Wrong);
    }
    let new = if *of == Measure::Heat {
        added(number * from + zero, -other_zero) / to
    } else {
        number * from / to
    };
    Ok(Value::from(steady(new)))
}

/// How many figures a number has at most in base 2 and 16; one less than
/// nothing takes them all.
const FIGURES: usize = 10;

pub(crate) fn to_digits(args: &Args<'_>, base: u32) -> Given {
    let number = args.whole(0)?;
    let all = i64::from(base).pow(FIGURES as u32);
    if !(-all / 2..all / 2).contains(&number) {
        return Err(Wrong);
    }
    let number = if number < 0 { number + all } else { number };
    text(if base == 2 {
        format!("{number:b}")
    } else {
        format!("{number:X}")
    })
}

pub(crate) fn from_digits(args: &Args<'_>, base: u32) -> Given {
    let figures = match args.value(0)? {
        Value::Number(number, _) => whole(number)?.to_string(),
        _ => args.text(0)?,
    };
    let sound = (1..=FIGURES).contains(&figures.len()) && !figures.starts_with(['+', '-']);
    let number = sound.then(|| i64::from_str_radix(&figures, base).ok());
    let number = number.flatten().ok_or(Wrong)?;
    let all = i64::from(base).pow(FIGURES as u32);
    let number = if number >= all / 2 {
        number - all
    } else {
        number
    };
    Ok(Value::from(number as f64))
}
