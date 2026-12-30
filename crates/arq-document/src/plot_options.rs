//! How a sheet's page setup says it is plotted (ADR 0074 D8): the boxes of
//! its Plot options, as AutoCAD keeps them.

use acadrust::Handle;
use acadrust::objects::Layout as CodecLayout;
use acadrust::xdata::{ExtendedDataRecord, XDataValue};

use crate::document::Document;
use crate::error::DocumentResult;
use crate::layers::Layer;

/// The application under which AutoCAD keeps, beside a page setup, whether
/// transparency is plotted: 1 or 0. One that says nothing has no such data.
const TRANSPARENCY: &str = "PLOTTRANSPARENCY";

/// What a page setup says of how its sheet is plotted.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct PlotOptions {
    /// Whether each line is as wide as its lineweight; else as thin as can
    /// be. Always when plot styles are used, as in AutoCAD.
    pub lineweights: bool,
    /// Whether the lineweights are reduced with the sheet.
    pub scale_lineweights: bool,
    /// Whether what is translucent is plotted so; `None` when the page says
    /// nothing of it.
    pub transparency: Option<bool>,
    /// Whether its plot style table is used.
    pub plot_styles: bool,
    /// Whether the paper's own objects go over what the viewports show;
    /// else under it.
    pub paper_on_top: bool,
}

impl Default for PlotOptions {
    /// As the page of a new layout says.
    fn default() -> Self {
        Self {
            lineweights: true,
            scale_lineweights: false,
            transparency: None,
            plot_styles: true,
            paper_on_top: true,
        }
    }
}

impl Document {
    /// The options of the page of `layout`.
    pub(crate) fn plot_options(&self, layout: &CodecLayout) -> PlotOptions {
        let flags = &layout.plot_flags;
        let said = self
            .cad()
            .object_xdata(layout.handle)
            .and_then(|data| data.get_record(TRANSPARENCY))
            .and_then(|record| record.values.first());
        PlotOptions {
            lineweights: flags.print_lineweights || flags.plot_plot_styles,
            scale_lineweights: flags.scale_lineweights,
            transparency: match said {
                Some(XDataValue::Integer32(on)) => Some(*on != 0),
                Some(XDataValue::Integer16(on)) => Some(*on != 0),
                _ => None,
            },
            plot_styles: flags.plot_plot_styles,
            paper_on_top: flags.draw_viewports_first,
        }
    }

    /// Says in the page of `layout` whether what is translucent is plotted
    /// so, or with `None` nothing of it.
    pub(crate) fn put_plot_transparency(
        &mut self,
        layout: Handle,
        on: Option<bool>,
    ) -> DocumentResult<()> {
        let Some(on) = on else {
            self.cad_mut()
                .remove_object_xdata_record(layout, TRANSPARENCY);
            return Ok(());
        };
        self.register_application(TRANSPARENCY)?;
        let mut record = ExtendedDataRecord::new(TRANSPARENCY);
        record.add_value(XDataValue::Integer32(i32::from(on)));
        self.cad_mut().set_object_xdata_record(layout, record);
        Ok(())
    }
}

impl Layer {
    /// Whether what is on it reaches the paper: not when the layer says so,
    /// nor on Defpoints, whatever it says, also of an external reference.
    pub fn reaches_paper(&self) -> bool {
        let own = self.name().rsplit('|').next().unwrap_or_default();
        self.is_plottable() && !own.eq_ignore_ascii_case(crate::dimension_block::DEFPOINTS)
    }
}

#[cfg(test)]
#[path = "plot_options_tests.rs"]
mod tests;
