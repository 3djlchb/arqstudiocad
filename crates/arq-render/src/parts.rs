//! Work split across the machine's cores: a shaded orbit's turn works out
//! every vertex again and paints every triangle again (ADR 0057 D8), each
//! independent of the others.
//!
//! Each part runs on a thread of its own, borrowed for the call and joined
//! before it returns (`std::thread::scope`): nothing outlives the call,
//! nothing is shared but what is read, and the parts come back in order,
//! so the result is the same, byte for byte, however many there are.

use std::sync::OnceLock;
use std::thread;

/// The threads the machine runs at once, as the system reports them; 1 if
/// it does not.
pub(crate) fn threads() -> usize {
    static THREADS: OnceLock<usize> = OnceLock::new();
    *THREADS.get_or_init(|| thread::available_parallelism().map_or(1, |n| n.get()))
}

/// The work below which a split does not pay for its threads: about as
/// many vertices as a thread works out while another starts.
pub(crate) const LEAST_WORK: usize = 20_000;

/// How many parts `work` is split into: one a thread, as long as each
/// keeps [`LEAST_WORK`].
pub(crate) fn parts_for(work: usize) -> usize {
    (work / LEAST_WORK).clamp(1, threads())
}

/// `f` of consecutive slices of `items`, in order, in `parts` parts of
/// about the same `weight`: each on its own thread, the first on this one.
pub(crate) fn each_part<T, R>(
    items: &[T],
    parts: usize,
    weight: impl Fn(&T) -> usize,
    f: impl Fn(&[T]) -> R + Sync,
) -> Vec<R>
where
    T: Sync,
    R: Send,
{
    let slices = split(items, parts, weight);
    if slices.len() == 1 {
        return vec![f(items)];
    }
    let f = &f;
    thread::scope(|s| {
        let rest: Vec<_> = slices[1..]
            .iter()
            .map(|&slice| s.spawn(move || f(slice)))
            .collect();
        let mut out = Vec::with_capacity(slices.len());
        out.push(f(slices[0]));
        out.extend(
            rest.into_iter()
                .map(|h| h.join().unwrap_or_else(|e| std::panic::resume_unwind(e))),
        );
        out
    })
}

/// `items` cut into at most `parts` consecutive slices of about the same
/// `weight`, none empty unless `items` is.
fn split<T>(items: &[T], parts: usize, weight: impl Fn(&T) -> usize) -> Vec<&[T]> {
    if parts <= 1 || items.len() <= 1 {
        return vec![items];
    }
    let parts = parts.min(items.len());
    let total: usize = items.iter().map(&weight).sum();
    let share = total.div_ceil(parts).max(1);
    // Cut where the running weight passes each share.
    let mut slices = Vec::with_capacity(parts);
    let (mut start, mut sum) = (0, 0);
    for (i, item) in items.iter().enumerate() {
        sum += weight(item);
        // Never after the last item: no part is empty.
        if sum >= share * (slices.len() + 1) && slices.len() + 1 < parts && i + 1 < items.len() {
            slices.push(&items[start..=i]);
            start = i + 1;
        }
    }
    slices.push(&items[start..]);
    slices
}

/// `f` of consecutive slices of `items`, in `parts` parts of about the
/// same `size`, each given its own stretch of `out`: `size` items of it an
/// item, one after the other, as many as all of `items` take. Each part on
/// its own thread, the first on this one.
pub(crate) fn each_part_into<T, A>(
    items: &[T],
    parts: usize,
    size: impl Fn(&T) -> usize,
    out: &mut [A],
    f: impl Fn(&[T], &mut [A]) + Sync,
) where
    T: Sync,
    A: Send,
{
    let slices = split(items, parts, &size);
    let mut rest = out;
    let mut jobs = Vec::with_capacity(slices.len());
    for slice in slices {
        let n: usize = slice.iter().map(&size).sum();
        let (here, after) = std::mem::take(&mut rest).split_at_mut(n);
        jobs.push((slice, here));
        rest = after;
    }
    let f = &f;
    let mut jobs = jobs.into_iter();
    let Some((first, first_out)) = jobs.next() else {
        return;
    };
    thread::scope(|s| {
        let rest: Vec<_> = jobs
            .map(|(slice, out)| s.spawn(move || f(slice, out)))
            .collect();
        f(first, first_out);
        for h in rest {
            h.join().unwrap_or_else(|e| std::panic::resume_unwind(e));
        }
    });
}

/// `f` of each band of `rows` rows of two row-major buffers, `a` with
/// `a_row` items a row and `b` with `b_row`, together with the band's
/// first row: each band on its own thread, the first on this one.
pub(crate) fn each_band<A, B>(
    a: &mut [A],
    a_row: usize,
    b: &mut [B],
    b_row: usize,
    rows: usize,
    f: impl Fn(&mut [A], &mut [B], usize) + Sync,
) where
    A: Send,
    B: Send,
{
    let rows = rows.max(1);
    if a_row == 0 || b_row == 0 {
        f(a, b, 0);
        return;
    }
    let f = &f;
    let mut bands = a
        .chunks_mut(a_row * rows)
        .zip(b.chunks_mut(b_row * rows))
        .enumerate();
    let Some((_, (first_a, first_b))) = bands.next() else {
        return;
    };
    thread::scope(|s| {
        let rest: Vec<_> = bands
            .map(|(n, (a, b))| s.spawn(move || f(a, b, n * rows)))
            .collect();
        f(first_a, first_b, 0);
        for h in rest {
            h.join().unwrap_or_else(|e| std::panic::resume_unwind(e));
        }
    });
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parts_come_back_in_order_and_cover_everything() {
        let items: Vec<usize> = (0..1000).collect();
        for parts in [1, 2, 3, 7, 16, 2000] {
            let got = each_part(&items, parts, |_| 1, <[usize]>::to_vec);
            assert!(got.len() <= parts.max(1));
            assert!(got.iter().all(|p| !p.is_empty()));
            assert_eq!(got.concat(), items, "{parts} parts");
        }
    }

    #[test]
    fn parts_share_the_weight() {
        // One heavy item, then light ones: the heavy one is a part alone.
        let mut items = vec![1000];
        items.extend([1; 1000]);
        let got = each_part(&items, 2, |w| *w, <[usize]>::len);
        assert_eq!(got, vec![1, 1000]);
        // A heavy one last: the cut comes before it, not after.
        let mut items = vec![1; 3];
        items.push(1000);
        let got = each_part(&items, 2, |w| *w, <[usize]>::len);
        assert!(got.iter().all(|n| *n > 0), "{got:?}");
    }

    #[test]
    fn no_items_is_one_empty_part() {
        let got = each_part(&[] as &[u8], 4, |_| 1, <[u8]>::len);
        assert_eq!(got, vec![0]);
    }

    #[test]
    fn parts_write_their_own_stretch_of_the_output() {
        // Item k takes k + 1 places, each written with k.
        let items: Vec<usize> = (0..50).collect();
        let total: usize = items.iter().map(|k| k + 1).sum();
        for parts in [1, 2, 3, 8, 100] {
            let mut out = vec![usize::MAX; total];
            each_part_into(
                &items,
                parts,
                |k| k + 1,
                &mut out,
                |part, out| {
                    let mut at = 0;
                    for &k in part {
                        out[at..at + k + 1].fill(k);
                        at += k + 1;
                    }
                    assert_eq!(at, out.len(), "the part's stretch exactly");
                },
            );
            let expected: Vec<usize> = items.iter().flat_map(|&k| vec![k; k + 1]).collect();
            assert_eq!(out, expected, "{parts} parts");
        }
    }

    #[test]
    fn bands_cover_every_row_once_knowing_where_they_start() {
        let (width, height) = (3, 10);
        for rows in [1, 3, 4, 10, 20] {
            let mut a = vec![0usize; width * height * 4];
            let mut b = vec![0usize; width * height];
            each_band(&mut a, width * 4, &mut b, width, rows, |a, b, first| {
                for (i, v) in b.iter_mut().enumerate() {
                    *v += first * width + i + 1;
                }
                for (i, v) in a.iter_mut().enumerate() {
                    *v += first * width * 4 + i + 1;
                }
            });
            assert_eq!(b, (1..=width * height).collect::<Vec<_>>(), "{rows} rows");
            assert_eq!(
                a,
                (1..=width * height * 4).collect::<Vec<_>>(),
                "{rows} rows"
            );
        }
    }

    #[test]
    fn a_split_is_small_work_kept_whole() {
        assert_eq!(parts_for(0), 1);
        assert_eq!(parts_for(LEAST_WORK - 1), 1);
        assert!(parts_for(LEAST_WORK * 64) == threads());
    }
}
