use super::*;
use crate::plot_style_lines::{PlotEnd, PlotJoin};

const RED: [u8; 3] = [255, 0, 0];
const BLACK: [u8; 3] = [0; 3];

/// A file with `text` in it, its checksum wrong, as some programs write it.
fn file_of(text: &str) -> Vec<u8> {
    let mut packer = ZlibEncoder::new(Vec::new(), Compression::best());
    packer.write_all(text.as_bytes()).unwrap();
    let packed = packer.finish().unwrap();
    let mut file = HEADING.to_vec();
    for number in [7, text.len() as u32, packed.len() as u32] {
        file.extend_from_slice(&number.to_le_bytes());
    }
    file.extend(packed);
    file
}

/// Three colors of an office's table, as AutoCAD writes them, with a key we
/// do not know.
const OFFICE: &str = "description=\"Plans, 1=thin\naci_table_available=TRUE\n\
scale_factor=1.0\napply_factor=FALSE\ncustom_lineweight_display_units=0\n\
aci_table{\n 0=\"Color_1\n 1=\"Color_2\n 2=\"Color_3\n}\nplot_style{\n \
0{\n  name=\"Color_1\n  localized_name=\"Color_1\n  description=\"walls \n  \
color=-1023410176\n  mode_color=-1023410176\n  color_policy=5\n  \
physical_pen_number=0\n  virtual_pen_number=0\n  screen=100\n  \
linepattern_size=0.5\n  linetype=31\n  adaptive_linetype=TRUE\n  \
lineweight=14\n  fill_style=73\n  end_style=4\n  join_style=5\n  novelty=9\n }\n \
1{\n  name=\"Color_2\n  color=-1\n  color_policy=3\n  screen=40\n  lineweight=16\n }\n \
2{\n  name=\"Color_3\n  color=-1006632961\n  color_policy=1\n  screen=100\n  lineweight=0\n }\n}\n\
custom_lineweight_table{\n 0=0\n 1=0.05\n 2=0.09\n 3=0.1\n 4=0.13\n 5=0.15\n 6=0.18\n \
7=0.2\n 8=0.25\n 9=0.3\n 10=0.35\n 11=0.4\n 12=0.45\n 13=0.5\n 14=0.53\n 15=0.254\n}\n";

#[test]
fn an_offices_table_is_read() {
    let table = PlotStyleTable::read(&file_of(OFFICE)).unwrap();
    assert_eq!(table.description(), "Plans, 1=thin");
    let walls = PlotPen {
        line: PlotLine::default(),
        color: Some(BLACK),
        grayscale: false,
        screening: 100,
        lineweight: Some(Lineweight::Hundredths(50)),
    };
    assert_eq!(table.pen(1), walls);
    let faint = PlotPen {
        line: PlotLine::default(),
        color: None,
        grayscale: true,
        screening: 40,
        lineweight: Some(Lineweight::Hundredths(25)),
    };
    assert_eq!(table.pen(2), faint);
    // The object's color, as two programs say it; and one it does not name.
    let plain = PlotStyleTable::plain().pen(1);
    assert_eq!(table.pen(3), plain);
    assert_eq!(table.pen(200), plain);
    assert_eq!((plain.color, plain.lineweight), (None, None));
}

#[test]
fn what_we_do_not_use_is_kept_in_its_place() {
    let table = PlotStyleTable::read(&file_of(OFFICE)).unwrap();
    let text = table.text();
    let first = |text: &str| {
        let from = text.find(" 0{").unwrap();
        text[from..text.find(" 1{").unwrap()].to_owned()
    };
    assert_eq!(first(&text), first(OFFICE));
    // The widths too, one with more decimals than we use.
    let widths = |text: &str| text[text.find("custom_lineweight_table").unwrap()..].to_owned();
    assert_eq!(widths(&text).trim_end_matches('\0'), widths(OFFICE));
    assert_eq!(PlotStyleTable::read(&table.file()), Ok(table));
}

#[test]
fn ours_say_what_their_names_say() {
    let ink = |table: &PlotStyleTable| table.pen(1).ink(RED);
    assert_eq!(ink(&PlotStyleTable::plain()), RED);
    assert_eq!(ink(&PlotStyleTable::monochrome()), BLACK);
    assert_eq!(ink(&PlotStyleTable::grayscale()), [76; 3]);
    assert_eq!(ink(&PlotStyleTable::screened(50)), [255, 128, 128]);
    assert_eq!(ink(&PlotStyleTable::screened(0)), [255; 3]);
    for table in [
        PlotStyleTable::plain(),
        PlotStyleTable::monochrome(),
        PlotStyleTable::grayscale(),
        PlotStyleTable::screened(25),
    ] {
        // Every color alike, and the object's width.
        for color in 1..=255 {
            assert_eq!(table.pen(color), table.pen(1), "{color}");
        }
        assert_eq!(table.pen(255).lineweight, None);
        assert_eq!(PlotStyleTable::read(&table.file()), Ok(table));
    }
}

#[test]
fn a_file_of_ours_is_written_as_the_programs_write_theirs() {
    let file = PlotStyleTable::monochrome().file();
    assert!(file.starts_with(b"PIAFILEVERSION_2.0,CTBVER1,compress\r\npmzlibcodec"));
    let number = |at: usize| u32::from_le_bytes(file[at..at + 4].try_into().unwrap());
    let mut text = Vec::new();
    ZlibDecoder::new(&file[60..])
        .read_to_end(&mut text)
        .unwrap();
    assert_eq!(number(48), adler32(&file[60..]));
    assert_eq!(number(52) as usize, text.len());
    assert_eq!(number(56) as usize, file.len() - 60);
    let text = String::from_utf8(text).unwrap();
    let last = "\n 254{\n  name=\"Color_255\n  localized_name=\"Color_255\n  \
        description=\"\n  color=-1023410176\n  mode_color=-1023410176\n  color_policy=5\n  \
        physical_pen_number=0\n  virtual_pen_number=0\n  screen=100\n  \
        linepattern_size=0.5\n  linetype=31\n  adaptive_linetype=TRUE\n  lineweight=0\n  \
        fill_style=73\n  end_style=4\n  join_style=5\n }\n}\ncustom_lineweight_table{\n 0=0\n 1=0.05\n";
    assert!(text.contains(last), "{}", &text[text.len() - 900..]);
    assert!(text.ends_with(" 26=2.11\n}\n\0"));
}

#[test]
fn a_known_checksum() {
    assert_eq!(adler32(b"Wikipedia"), 0x11E6_0398);
}

#[test]
fn a_color_is_changed_and_changed_back() {
    let mut table = PlotStyleTable::plain();
    table.set_color(7, Some([10, 20, 30]));
    table.set_width(7, Some(35));
    table.set_width(8, Some(33));
    table.set_grayscale(9, true);
    table.set_screening(9, 200);
    table.set_description("Ours\nof 2026");
    let read = PlotStyleTable::read(&table.file()).unwrap();
    assert_eq!(read, table);
    assert_eq!(read.description(), "Ours of 2026");
    assert_eq!(read.pen(7).color, Some([10, 20, 30]));
    assert_eq!(read.pen(7).lineweight, Some(Lineweight::Hundredths(35)));
    // One no program offers is added to the table's.
    assert_eq!(read.pen(8).lineweight, Some(Lineweight::Hundredths(33)));
    assert_eq!(read.widths().len(), 28);
    assert_eq!((read.pen(9).grayscale, read.pen(9).screening), (true, 100));
    // White is a color, not "the object's".
    table.set_color(10, Some([255; 3]));
    assert_eq!(table.pen(10).color, Some([255; 3]));
    for color in [7, 10] {
        table.set_color(color, None);
        table.set_width(color, None);
        assert_eq!(table.pen(color), PlotStyleTable::plain().pen(color));
    }
    // None is no color: nothing changes, and it is as the object says.
    let before = table.clone();
    table.set_color(0, Some(RED));
    assert_eq!((table.pen(0).color, &table), (None, &before));
}

#[test]
fn letters_no_byte_has_are_kept() {
    for said in ["Láminas de instalación", "図面 ñ"] {
        let mut table = PlotStyleTable::plain();
        table.set_description(said);
        let read = PlotStyleTable::read(&table.file()).unwrap();
        assert_eq!(read.description(), said);
    }
}

#[test]
fn what_is_not_a_table_is_said() {
    let read = |file: &[u8]| PlotStyleTable::read(file).unwrap_err();
    assert_eq!(read(b""), PlotStyleProblem::NotATable);
    assert_eq!(read(b"%PDF-1.7"), PlotStyleProblem::NotATable);
    let mut by_name = PlotStyleTable::plain().file();
    by_name[19..26].copy_from_slice(b"STBVER1");
    assert_eq!(read(&by_name), PlotStyleProblem::ByName);
    let whole = PlotStyleTable::plain().file();
    for size in [48, 60, 61, whole.len() / 2, whole.len() - 5] {
        assert_eq!(read(&whole[..size]), PlotStyleProblem::Damaged, "{size}");
    }
    assert_eq!(read(&file_of("")), PlotStyleProblem::Damaged);
    assert_eq!(
        read(&file_of("plot_style{\n}\n")),
        PlotStyleProblem::Damaged
    );
    let wide = OFFICE.replace("14=0.53", "14=wide");
    assert_eq!(read(&file_of(&wide)), PlotStyleProblem::Damaged);
}

const VALUES: [(PlotStyleValue, i32, i32); 10] = [
    // What a plain table says, and another it may.
    (PlotStyleValue::Grayscale, 0, 1),
    (PlotStyleValue::Dithering, 1, 0),
    (PlotStyleValue::Adaptive, 1, 0),
    (PlotStyleValue::Screening, 100, 40),
    (PlotStyleValue::Linetype, 31, 13),
    (PlotStyleValue::End, 4, 2),
    (PlotStyleValue::Join, 5, 1),
    (PlotStyleValue::Fill, 73, 66),
    (PlotStyleValue::Pen, 0, 7),
    (PlotStyleValue::VirtualPen, 0, 200),
];

#[test]
fn everything_a_table_says_is_changed_and_written() {
    let plain = PlotStyleTable::plain();
    for (value, own, other) in VALUES {
        assert_eq!(plain.value(5, value), own, "{value:?}");
        let mut table = plain.clone();
        assert!(table.set_value(5, value, other), "{value:?}");
        let read = PlotStyleTable::read(&table.file()).unwrap();
        assert_eq!(read.value(5, value), other, "{value:?}");
        assert_eq!(read.value(6, value), own, "{value:?}");
        // The others it says are as they were.
        for (kept, own, _) in VALUES.iter().filter(|(v, ..)| *v != value) {
            assert_eq!(read.value(5, *kept), *own, "{value:?} {kept:?}");
        }
        table.reset(5);
        assert_eq!(table, plain, "{value:?}");
    }
}

#[test]
fn a_value_a_table_cannot_have_changes_nothing() {
    let mut table = PlotStyleTable::plain();
    for (value, wrong) in [
        (PlotStyleValue::Grayscale, 2),
        (PlotStyleValue::Screening, 101),
        (PlotStyleValue::Linetype, 32),
        (PlotStyleValue::End, 5),
        (PlotStyleValue::Join, 4),
        (PlotStyleValue::Fill, 63),
        (PlotStyleValue::Pen, 33),
        (PlotStyleValue::VirtualPen, -1),
    ] {
        assert!(!table.set_value(5, value, wrong), "{value:?}");
    }
    assert!(!table.set_value(0, PlotStyleValue::End, 1));
    assert_eq!(table, PlotStyleTable::plain());
}

#[test]
fn a_reset_color_is_the_objects_again() {
    let mut table = PlotStyleTable::monochrome();
    table.set_width(3, Some(70));
    table.set_screening(3, 20);
    table.reset(3);
    let plain = PlotStyleTable::plain();
    assert_eq!(table.styles[2], plain.styles[2], "nothing more is said");
    assert_eq!(table.pen(4).color, Some([0; 3]));
}

#[test]
fn an_office_plots_in_black_but_for_the_grays() {
    let table = PlotStyleTable::office();
    let black = |color| table.pen(color).color == Some([0; 3]);
    assert!((1..250).all(black));
    assert!((250..=255).all(|color| table.pen(color).color.is_none()));
}

#[test]
fn a_tables_lines_are_as_its_numbers_say() {
    let mut table = PlotStyleTable::plain();
    assert!(table.pen(1).line.is_the_objects());
    assert_eq!(table.pen(1).line.dashes(), None);
    for (value, number) in [
        (PlotStyleValue::Linetype, 3),
        (PlotStyleValue::End, 0),
        (PlotStyleValue::Join, 2),
    ] {
        assert!(table.set_value(1, value, number));
    }
    let line = table.pen(1).line;
    assert_eq!((line.end, line.join), (PlotEnd::Butt, PlotJoin::Round));
    assert_eq!(line.dashes(), Some(vec![3.0, -1.0, 0.0, -1.0]));
    assert!(!line.is_the_objects());
    // Solid is a linetype too: whole, whatever the object's is.
    assert!(table.set_value(2, PlotStyleValue::Linetype, 0));
    assert_eq!(table.pen(2).line.dashes(), Some(Vec::new()));
}

#[test]
fn a_tables_scale_reaches_the_linetypes_that_are_not_isos() {
    let mut table = PlotStyleTable::plain();
    assert!(table.set_value(1, PlotStyleValue::Linetype, 16));
    assert!(table.set_value(2, PlotStyleValue::Linetype, 17));
    let dashes = |table: &PlotStyleTable, color| table.pen(color).line.dashes().unwrap();
    let iso = dashes(&table, 2);
    assert_eq!(
        (table.linetype_scale(), dashes(&table, 1)),
        (None, vec![0.0, -6.0])
    );
    table.set_linetype_scale(Some(2.5));
    let table = PlotStyleTable::read(&table.file()).unwrap();
    assert_eq!(table.linetype_scale(), Some(2.5));
    assert_eq!(
        (dashes(&table, 1), dashes(&table, 2)),
        (vec![0.0, -15.0], iso)
    );
    let mut table = table;
    table.set_linetype_scale(None);
    assert_eq!(
        (table.linetype_scale(), dashes(&table, 1)),
        (None, vec![0.0, -6.0])
    );
}

#[test]
fn other_widths_leave_each_color_its_own() {
    let mut table = PlotStyleTable::plain();
    table.set_width(1, Some(9));
    table.set_width(2, Some(70));
    assert!(!table.set_widths(&[9, 50]), "70 is missing");
    assert_eq!(table.widths(), PlotStyleTable::plain().widths());
    assert!(table.set_widths(&[70, 33, 9, 33]));
    let read = PlotStyleTable::read(&table.file()).unwrap();
    assert_eq!(read.widths(), [9, 33, 70]);
    let wide = |color| read.pen(color).lineweight;
    assert_eq!(wide(1), Some(Lineweight::Hundredths(9)));
    assert_eq!((wide(2), wide(3)), (Some(Lineweight::Hundredths(70)), None));
}
