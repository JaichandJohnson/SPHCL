"""Export SMO monthly laboratory tables to PowerPoint and Excel.

The slide sequence follows the submitted August 2026 SMO conference deck.
All values are computed from completed results; there are no embedded numbers.
"""
import io
from datetime import date
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN
from pptx.enum.shapes import MSO_SHAPE
import xlsxwriter

NAVY=RGBColor(17,39,69)
TEAL=RGBColor(0,132,149)
PALE=RGBColor(235,245,249)
WHITE=RGBColor(255,255,255)
INK=RGBColor(38,55,74)


def table_columns(section):
    if section["id"] == "mr":
        return [("District", "name"), ("Patients tested", "completed"),
                ("Positive patients", "positive"), ("Measles-positive patients", "measles"),
                ("Rubella-positive patients", "rubella")]
    if section["kind"] == "test":
        return [("Test", "name"), ("Tests completed", "completed"),
                ("Positives", "positive"), ("Remarks", "remarks")]
    patient_section = section["id"] in {"pertussis", "rabies"}
    return [("Hospital" if section["kind"] == "hospital" else "District", "name"),
            ("Patients tested" if patient_section else "Tests completed", "completed"),
            ("Positive patients" if patient_section else "Positive tests", "positive"),
            ("Remarks", "remarks")]


def table_data(section):
    rows=section["rows"]
    cols=table_columns(section)
    if section["kind"] == "test":
        return rows
    totals={"name":"Total","completed":section["total"],
            "positive":section["positives"],"measles":section.get("measles",0),
            "rubella":section.get("rubella",0),"remarks":""}
    return rows+[totals]


def _set_text(cell, text, size=11, bold=False, color=INK):
    cell.text=str(text)
    cell.margin_left=Inches(0.09)
    cell.margin_right=Inches(0.09)
    cell.margin_top=Inches(0.04)
    cell.margin_bottom=Inches(0.02)
    for paragraph in cell.text_frame.paragraphs:
        paragraph.alignment=PP_ALIGN.LEFT
        for run in paragraph.runs:
            run.font.name="Aptos"
            run.font.size=Pt(size)
            run.font.bold=bold
            run.font.color.rgb=color


def _text_box(slide, left, top, width, height, text, size=20, bold=False, color=NAVY):
    shape=slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    frame=shape.text_frame
    frame.word_wrap=True
    frame.text=text
    for p in frame.paragraphs:
        for run in p.runs:
            run.font.name="Aptos Display"
            run.font.size=Pt(size)
            run.font.bold=bold
            run.font.color.rgb=color
    return shape


def build_pptx(report):
    ppt=Presentation()
    ppt.slide_width=Inches(13.33)
    ppt.slide_height=Inches(7.5)
    label=f'{report.get("date_from", report["start"])} to {report.get("date_to", report["end_exclusive"])}'
    start=report["start"]
    inclusive=date.fromisoformat(report["end_exclusive"]).toordinal()-1
    end=date.fromordinal(inclusive).isoformat()
    cover=ppt.slides.add_slide(ppt.slide_layouts[6])
    bg=cover.background.fill
    bg.solid(); bg.fore_color.rgb=NAVY
    _text_box(cover,0.85,1.50,11,1.0,"MDS and VPD Surveillance Section",
              32,True,WHITE)
    _text_box(cover,0.85,2.75,11,0.9,"MONTHLY STATISTICS",
              26,True,WHITE)
    _text_box(cover,0.85,4.05,11,0.7,label,24,True,RGBColor(103,226,228))
    _text_box(cover,0.85,5.20,11,0.48,
              f"Records registered during reporting period: {report.get('total_registered_records', 0)}",
              19,True,WHITE)
    _text_box(cover,0.85,6.65,11,0.5,
              "State Public Health & Clinical Laboratory, Thiruvananthapuram",15,False,WHITE)
    slide_number=1
    for section in report["sections"]:
        columns=table_columns(section)
        entries=table_data(section)
        # New catalogue tests can make a fixed conference page much longer.
        # Keep readable 10pt tables by continuing each section on extra slides.
        chunk_size=15
        chunks=[entries[i:i+chunk_size] for i in range(0,len(entries),chunk_size)] or [[]]
        for chunk_index,chunk in enumerate(chunks):
            slide=ppt.slides.add_slide(ppt.slide_layouts[6])
            slide_number+=1
            band=slide.shapes.add_shape(MSO_SHAPE.RECTANGLE,0,0,ppt.slide_width,Inches(0.16))
            band.fill.solid();band.fill.fore_color.rgb=TEAL
            band.line.fill.background()
            title=section["title"]
            if len(chunks)>1:
                title+=f" ({chunk_index+1}/{len(chunks)})"
            _text_box(slide,0.60,0.42,12.0,0.63,title,25,True,NAVY)
            _text_box(slide,0.62,1.06,12,0.35,f"Results completed: {start} to {end}",11,False,INK)
            rows=len(chunk)+1
            row_height=min(0.39, 5.25/max(1,rows))
            table_shape=slide.shapes.add_table(rows,len(columns),
                Inches(0.57),Inches(1.58),Inches(12.2),Inches(max(0.5,row_height*rows)))
            table=table_shape.table
            widths=([4.2,2.0,2.0,2.0,2.0] if len(columns)==5
                    else [5.4,1.8,1.55,3.45])
            for ci,w in enumerate(widths):
                table.columns[ci].width=Inches(w)
            for ci,(heading,key) in enumerate(columns):
                cell=table.cell(0,ci)
                cell.fill.solid();cell.fill.fore_color.rgb=NAVY
                _set_text(cell,heading,10,True,WHITE)
            for ri,row in enumerate(chunk,1):
                for ci,(_,key) in enumerate(columns):
                    cell=table.cell(ri,ci)
                    cell.fill.solid()
                    cell.fill.fore_color.rgb=PALE if ri%2==0 else WHITE
                    _set_text(cell,row.get(key,""),10,
                              ri==len(chunk) and row.get("name")=="Total",INK)
            _text_box(slide,0.58,6.90,11.5,0.30,
                      "Results by date  •  Data are live; verify assay catalogue and remarks",9,False,INK)
            _text_box(slide,12.2,6.90,0.5,0.25,str(slide_number),9,False,INK)
    closing=ppt.slides.add_slide(ppt.slide_layouts[6])
    closing.background.fill.solid()
    closing.background.fill.fore_color.rgb=NAVY
    _text_box(closing,3.0,2.8,8.0,1.0,"Thank you",46,True,WHITE)
    out=io.BytesIO();ppt.save(out);out.seek(0)
    return out


def build_xlsx(report):
    out=io.BytesIO()
    wb=xlsxwriter.Workbook(out,{"in_memory":True})
    h=wb.add_format({"bold":True,"font_color":"#FFFFFF","bg_color":"#112745",
                     "text_wrap":True,"valign":"vcenter"})
    title=wb.add_format({"bold":True,"font_size":16,"font_color":"#112745"})
    number=wb.add_format({"num_format":"0"})
    for section in report["sections"]:
        ws=wb.add_worksheet(section["id"][:31])
        ws.write(0,0,"Monthly statistics — "+report.get("date_from",report["start"])+" to "+report.get("date_to",report["end_exclusive"]),title)
        ws.write(1,0,section["title"])
        ws.write(3,0,"Records registered during period: "+str(report.get("total_registered_records", 0)))
        ws.write(2,0,"Results completed: "+report["start"]+" to "+
                 date.fromordinal(date.fromisoformat(report["end_exclusive"]).toordinal()-1).isoformat())
        cols=table_columns(section)
        for ci,(label,key) in enumerate(cols):ws.write(4,ci,label,h)
        for ri,row in enumerate(table_data(section),5):
            for ci,(_,key) in enumerate(cols):
                val=row.get(key,"")
                ws.write(ri,ci,val,number if isinstance(val,int) else None)
        ws.freeze_panes(5,0)
        ws.set_column(0,0,40)
        ws.set_column(1,2,20)
        ws.set_column(3,3,45)
        ws.autofilter(4,0,max(5,4+len(table_data(section))),len(cols)-1)
    ws=wb.add_worksheet("Definitions")
    for i,note in enumerate([report["completion_basis"]]+report["notes"]):
        ws.write(i,0,note)
    ws.set_column(0,0,115)
    wb.close();out.seek(0)
    return out
