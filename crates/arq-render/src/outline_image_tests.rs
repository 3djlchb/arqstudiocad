use super::*;

const RED: [u8; 4] = [255, 0, 0, 255];

/// The alpha of pixel (`x`, `y`).
fn alpha(image: &Image, x: u32, y: u32) -> u8 {
    image.pixels[((y * image.width + x) * 4 + 3) as usize]
}

fn total(image: &Image) -> f64 {
    let sum: u64 = image
        .pixels
        .iter()
        .skip(3)
        .step_by(4)
        .map(|&a| u64::from(a))
        .sum();
    sum as f64 / 255.0
}

#[test]
fn a_level_stroke_covers_whole_rows_half_a_width_past_its_ends() {
    let image = outline_image(&[vec![(5.0, 10.0), (15.0, 10.0)]], (30, 20), RED, 2.0);
    for y in 0..20 {
        for x in 0..30 {
            let inside = (9..11).contains(&y) && (4..16).contains(&x);
            assert_eq!(
                alpha(&image, x, y),
                if inside { 255 } else { 0 },
                "{x}, {y}"
            );
        }
    }
    let at = (10 * 30 + 8) * 4;
    assert_eq!(image.pixels[at..at + 4], RED);
}

#[test]
fn a_slanted_stroke_covers_its_area_with_soft_edges() {
    // 3-4-5: 50 pixels long, 2 wide, and a pixel past each end.
    let path = vec![(20.0, 20.0), (50.0, 60.0)];
    for path in [path.clone(), path.into_iter().rev().collect()] {
        let image = outline_image(&[path], (80, 80), RED, 2.0);
        assert!((total(&image) - 104.0).abs() < 1.5, "{}", total(&image));
        assert!(
            image
                .pixels
                .iter()
                .skip(3)
                .step_by(4)
                .any(|a| (1..255).contains(a))
        );
    }
}

#[test]
fn crossing_strokes_of_a_translucent_color_are_no_darker() {
    let paths = [
        vec![(0.0, 10.0), (20.0, 10.0)],
        vec![(10.0, 0.0), (10.0, 20.0)],
    ];
    let image = outline_image(&paths, (20, 20), [200, 100, 0, 128], 2.0);
    let at = |x: usize, y: usize| image.pixels[(y * 20 + x) * 4..][..4].to_vec();
    assert_eq!(at(10, 10), [100, 50, 0, 128], "premultiplied");
    assert_eq!(at(3, 10), at(10, 10));
    assert_eq!(at(3, 3), [0; 4]);
}

#[test]
fn what_is_outside_or_no_number_is_left_out_without_harm() {
    let far = 1e15;
    let paths = [
        vec![(-far, 5.0), (far, 5.0)],
        vec![(-50.0, -50.0), (-10.0, -10.0)],
        vec![(f64::NAN, 0.0), (5.0, 5.0)],
        vec![(3.0, 15.0)],
        Vec::new(),
    ];
    let image = outline_image(&paths, (20, 20), RED, 2.0);
    for y in 0..20 {
        for x in 0..20 {
            let row = (4..6).contains(&y);
            assert_eq!(alpha(&image, x, y), if row { 255 } else { 0 }, "{x}, {y}");
        }
    }
}

#[test]
fn a_segment_of_no_length_is_a_square_as_wide_as_the_stroke() {
    let image = outline_image(&[vec![(10.0, 10.0); 2]], (20, 20), RED, 2.0);
    assert_eq!(total(&image), 4.0);
    assert_eq!(alpha(&image, 9, 9), 255);
}
