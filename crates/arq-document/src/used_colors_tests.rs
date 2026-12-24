//! Tests of the colors a drawing uses. The counts are worked out by hand.

use super::*;
use crate::test_dxf::dxf;

/// A line from the origin with `color`'s codes.
fn line(color: &[&'static str]) -> Vec<&'static str> {
    let mut codes = vec!["0", "LINE", "8", "0"];
    codes.extend_from_slice(color);
    codes.extend(["10", "0", "20", "0", "11", "4", "21", "0"]);
    codes
}

/// A solid hatch of a square of 4 with `color`'s codes and `end` after it.
fn hatch(color: &[&'static str], end: &[&'static str]) -> Vec<&'static str> {
    let mut codes = vec!["0", "HATCH", "8", "0"];
    codes.extend_from_slice(color);
    codes.extend([
        "10", "0", "20", "0", "30", "0", "210", "0", "220", "0", "230", "1", "2", "SOLID", "70",
        "1", "71", "0", "91", "1", "92", "3", "72", "0", "73", "1", "93", "4", "10", "0", "20",
        "0", "10", "4", "20", "0", "10", "4", "20", "4", "10", "0", "20", "4", "97", "0", "75",
        "0", "76", "1", "98", "0",
    ]);
    codes.extend_from_slice(end);
    codes
}

/// `(color, layers, objects)` of each color `entities` use.
fn used(entities: &[&[&'static str]]) -> Vec<(Color, usize, usize)> {
    let doc = dxf(&[("0", 0, 7), ("Walls", 0, 30)], &[], entities);
    let own = |u: UsedColor| (u.color, u.layers, u.objects);
    doc.used_colors().into_iter().map(own).collect()
}

const TEAL: Color = Color::Rgb {
    r: 0,
    g: 128,
    b: 128,
};

#[test]
fn the_layers_colors_come_first_and_the_objects_own_are_counted() {
    let red = line(&["62", "1"]);
    // True color goes before the index beside it: 0x008080.
    let teal = line(&["62", "134", "420", "32896"]);
    let (by_layer, by_block) = (line(&[]), line(&["62", "0"]));
    let found = used(&[&red, &by_layer, &teal, &red, &by_block]);
    let own: Vec<_> = found.iter().filter(|(_, _, n)| *n > 0).copied().collect();
    assert_eq!(own, [(Color::Index(1), 0, 2), (TEAL, 0, 1)]);
    let of_layers = |c| {
        found
            .iter()
            .position(|(color, n, _)| *color == c && *n == 1)
    };
    let walls = of_layers(Color::Index(30)).expect("the layer's color");
    assert!(walls < found.iter().position(|u| *u == own[0]).unwrap());
}

#[test]
fn a_hatch_has_its_background_and_a_gradient_its_two_colors() {
    // 0xC3000003: index 3 behind; 0xC3000001, the same as its own.
    let behind = |raw| ["1001", "HATCHBACKGROUNDCOLOR", "1071", raw];
    let green = hatch(&["62", "1"], &behind("-1023410173"));
    let same = hatch(&["62", "1"], &behind("-1023410175"));
    let shaded = [
        "450", "1", "451", "0", "460", "0", "461", "0", "452", "0", "462", "0", "453", "2", "463",
        "0", "63", "5", "463", "1", "63", "134", "421", "32896", "470", "LINEAR",
    ];
    let gradient = hatch(&["62", "6"], &shaded);
    let found = used(&[&green, &same, &gradient]);
    let own: Vec<_> = found.into_iter().filter(|(_, _, n)| *n > 0).collect();
    let expected = [
        (Color::Index(1), 0, 2),
        (Color::Index(3), 0, 1),
        (Color::Index(5), 0, 1),
        (TEAL, 0, 1),
    ];
    assert_eq!(own, expected);
}
