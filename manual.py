from pathlib import Path
import csv, json, xml.etree.ElementTree as ET, re, sys
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, PageBreak, Table, TableStyle, Image, Flowable
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

project = Path(__file__).resolve().parent
D = Path(sys.argv[1]) if len(sys.argv) > 1 else project / 'manual-build'
out = Path(sys.argv[2]) if len(sys.argv) > 2 else project / 'ESP32-S31-用户手册-A2-EVT.pdf'
out.parent.mkdir(parents=True, exist_ok=True)
assets = D
# rebuild-manual.ps1 exports sch.pdf. Create a tightly cropped PNG for the overview page when needed.
if not (assets / 'sch-1-crop.png').is_file():
    import pymupdf
    sch_pdf = assets / 'sch.pdf'
    if sch_pdf.is_file():
        doc = pymupdf.open(str(sch_pdf))
        pix = doc[0].get_pixmap(matrix=pymupdf.Matrix(2, 2), alpha=False)
        raw = assets / 'sch-1.png'
        pix.save(str(raw))
        from PIL import Image
        im = Image.open(raw).convert('RGB')
        px = im.load(); xs=[]; ys=[]
        for y in range(im.height):
            for x in range(im.width):
                if min(px[x, y]) < 180:
                    xs.append(x); ys.append(y)
        if xs:
            box=(max(0,min(xs)-80), max(0,min(ys)-80), min(im.width,max(xs)+80), min(im.height,max(ys)+80))
            im.crop(box).save(assets / 'sch-1-crop.png')
        else:
            im.save(assets / 'sch-1-crop.png')
    else:
        raise FileNotFoundError(sch_pdf)

pdfmetrics.registerFont(TTFont('SimHei', r'C:\Windows\Fonts\simhei.ttf'))
PAGE_W, PAGE_H = A4
NAVY = colors.HexColor('#123B5D')
TEAL = colors.HexColor('#087E8B')
DARK = colors.HexColor('#1F2933')
GREY = colors.HexColor('#667085')
PALE = colors.HexColor('#F6F9FA')
LIGHT = colors.HexColor('#EAF2F5')
ORANGE = colors.HexColor('#B65C00')
WARM = colors.HexColor('#FFF4E5')

styles = getSampleStyleSheet()
styles.add(ParagraphStyle(name='TitleCN', fontName='SimHei', fontSize=23, leading=29, textColor=NAVY, alignment=TA_CENTER, spaceAfter=8*mm))
styles.add(ParagraphStyle(name='SubCN', fontName='SimHei', fontSize=11, leading=17, textColor=GREY, alignment=TA_CENTER, spaceAfter=8*mm))
styles.add(ParagraphStyle(name='H1CN', fontName='SimHei', fontSize=16, leading=21, textColor=NAVY, spaceBefore=1*mm, spaceAfter=4*mm))
styles.add(ParagraphStyle(name='H2CN', fontName='SimHei', fontSize=12, leading=16, textColor=TEAL, spaceBefore=2*mm, spaceAfter=2*mm))
styles.add(ParagraphStyle(name='BodyCN', fontName='SimHei', fontSize=9.2, leading=14, textColor=DARK, spaceAfter=2.5*mm))
styles.add(ParagraphStyle(name='SmallCN', fontName='SimHei', fontSize=7.7, leading=10.2, textColor=DARK))
styles.add(ParagraphStyle(name='TinyCN', fontName='SimHei', fontSize=6.6, leading=8.2, textColor=DARK))
styles.add(ParagraphStyle(name='WarnCN', fontName='SimHei', fontSize=9.2, leading=14, textColor=ORANGE, backColor=WARM, borderColor=colors.HexColor('#F2C078'), borderWidth=0.6, borderPadding=6, spaceAfter=3*mm))
styles.add(ParagraphStyle(name='CaptionCN', fontName='SimHei', fontSize=7.4, leading=10, textColor=GREY, alignment=TA_CENTER, spaceBefore=1.5*mm, spaceAfter=2*mm))
P=lambda t,s='BodyCN':Paragraph(str(t),styles[s])

def footer(canvas, doc):
    canvas.saveState()
    canvas.setStrokeColor(colors.HexColor('#D5DEE5'))
    canvas.line(18*mm,14*mm,PAGE_W-18*mm,14*mm)
    canvas.setFont('SimHei',7)
    canvas.setFillColor(GREY)
    canvas.drawString(18*mm,9*mm,'ESP32-S31 A2-EVT 用户手册 | 当前 ZIP 版本 | 工程验证版')
    canvas.drawRightString(PAGE_W-18*mm,9*mm,str(doc.page))
    canvas.restoreState()

def make_table(data,widths,small=False):
    rows=[]
    for i,row in enumerate(data):
        rows.append([P(c,'TinyCN' if small else 'SmallCN') for c in row])
    t=Table(rows,colWidths=widths,repeatRows=1,hAlign='LEFT')
    st=[('VALIGN',(0,0),(-1,-1),'TOP'),('GRID',(0,0),(-1,-1),0.35,colors.HexColor('#C9D4DC')),('LEFTPADDING',(0,0),(-1,-1),4),('RIGHTPADDING',(0,0),(-1,-1),4),('TOPPADDING',(0,0),(-1,-1),4),('BOTTOMPADDING',(0,0),(-1,-1),4),('BACKGROUND',(0,0),(-1,0),NAVY),('TEXTCOLOR',(0,0),(-1,0),colors.white)]
    if len(rows)>1: st.append(('BACKGROUND',(0,1),(-1,-1),PALE))
    t.setStyle(TableStyle(st)); return t

class Topology(Flowable):
    def __init__(self,w=170*mm,h=48*mm):self.width=w;self.height=h
    def draw(self):
        c=self.canv; s=mm
        boxes=[('J2  +5V',5,24,25,14,colors.HexColor('#DDEBF7')),('U2  MP1584\n单颗 Buck',43,24,34,14,colors.HexColor('#DFF3EF')),('+3V3\n公共电源域',94,24,30,14,colors.HexColor('#E6F0FF')),('MCU / TF / LCD\nAudio / J13',137,24,35,14,colors.HexColor('#F2E9FF')),('J12\n+3V3_EXT',5,3,25,12,colors.HexColor('#FFF1D6')),('U8\n反向电流阻断',43,3,34,12,colors.HexColor('#FFF1D6'))]
        for txt,x,y,w,h,col in boxes:
            c.setFillColor(col);c.setStrokeColor(colors.HexColor('#8FA5B5'));c.roundRect(x*s,y*s,w*s,h*s,2*s,fill=1,stroke=1)
            c.setFillColor(DARK);c.setFont('SimHei',7.2)
            lines=txt.split('\\n')
            for i,line in enumerate(lines):c.drawCentredString((x+w/2)*s,(y+h/2+(len(lines)-1)/2-i*4)*s,line)
        c.setStrokeColor(TEAL);c.setLineWidth(1.1)
        for x1,y1,x2,y2 in [(30,31,43,31),(77,31,94,31),(124,31,137,31),(30,9,43,9),(77,9,94,9),(60,24,60,15)]:c.line(x1*s,y1*s,x2*s,y2*s)
        c.setFillColor(ORANGE);c.setFont('SimHei',6.8);c.drawString(82*s,38*s,'D4 外部 bootstrap 到 BUCK_BST');c.drawString(82*s,13*s,'C38 输入去耦，C39 输出去耦')

root=ET.parse(project/'reports/s31.xml').getroot()
comps={c.get('ref'):c.findtext('value','') for c in root.findall('components/comp')}
net_by_pin={f"{n.get('ref')}.{n.get('pin')}":net.get('name','') for net in root.findall('nets/net') for n in net.findall('node')}
with (project/'pins.csv').open(encoding='utf-8-sig',newline='') as f: pins=list(csv.DictReader(f))
u1=[r for r in pins if r['位号']=='U1']
drc_path = D/'board-drc.json' if (D/'board-drc.json').is_file() else project/'reports/drc.json'
erc_path = D/'board-erc.json' if (D/'board-erc.json').is_file() else project/'reports/erc.json'
with drc_path.open(encoding='utf-8') as f: drc=json.load(f)
with erc_path.open(encoding='utf-8') as f: erc=json.load(f)

def netlabel(x):return 'NC' if x.startswith('unconnected') else x.lstrip('/')

def page_title(story,title,desc=None):
    story.append(P(title,'H1CN'))
    if desc: story.append(P(desc,'BodyCN'))

story=[Spacer(1,15*mm),P('ESP32-S31 电路板用户手册','TitleCN'),P('A2-EVT 当前 ZIP 版本','SubCN'),P('本手册根据用户提供的 `esp32-s31.zip` 重新检查和生成。工程主控为 ESP32-S31-WROOM-1-N16R16V。', 'BodyCN')]
story.append(make_table([
 ['项目','当前版本状态'],
 ['工程规模','105 个原理图器件，95 个命名网络，112 个 XML 网络，17 个显式 NC'],
 ['PCB','双层 80 x 80 mm，109 个封装，1443 段走线，366 个过孔'],
 ['电源','U2 MP1584 单颗 Buck，U6/U7 删除，U8 负责 J12 反向电流阻断'],
 ['接口','J12 +3V3_EXT 独立输入，J13 INMP441 模块接口'],
 ['静态校验','ERC 0，DRC 0 errors、22 warnings，未布线 0'],
 ['适用边界','工程验证版，尚未完成样板上电和外设功能实测'],
],[40*mm,133*mm]))
story += [Spacer(1,6*mm),P('使用前必读','H2CN'),P('本手册说明当前工程的连接和使用边界。ERC、DRC 和网表检查属于文件级验证，不代表 PCB 已制造、焊接或功能通过。禁止直接投板。', 'WarnCN'),PageBreak()]

page_title(story,'1 版本与板面概览','当前版本来自用户提供的 ZIP。ZIP 中原理图网表与此前版本一致，PCB 重新布线并增加 25 段走线和 10 个过孔。')
story += [Image(str(assets/'front.png'),width=165*mm,height=165*mm),P('图 1  PCB 正面 3D 总览，图像来自当前 ZIP 工程','CaptionCN'),P('板框名义尺寸为 80 x 80 mm，板厚 1.60 mm。接口位置、外壳开孔和排线插入方向仍需实物试装。','WarnCN'),PageBreak()]

page_title(story,'2 背面与主要接口','背面放置 J13 INMP441 模块接口、J9 LCD FPC、J10 触摸 FPC 和电源相关器件。')
story += [Image(str(assets/'back.png'),width=165*mm,height=165*mm),P('图 2  PCB 背面 3D 总览','CaptionCN'),make_table([
 ['接口','用途','关键限制'],['J2','5 V 主输入','与 J12 互斥，核对极性，建议使用限流电源'],['J3','USB-A Host','受控 +5 V 输出，摄像头和其他外设功能待固件验证'],['J4','microSD','Slot 1 单线 3.3 V，GPIO38 卡检测'],['J5','8 Ω 扬声器','桥接输出，两端不得接地'],['J9 / J10','LCD / 电容触摸 FPC','裸屏料号、触点面、厚度和背光参数待核'],['J11','Type-C 烧录','CH340C 手动 BOOT/RESET，未使用自动下载'],['J12 / J13','独立 3.3 V / INMP441','J12 与 J2 互斥，J13 为模块接口']],[31*mm,54*mm,88*mm],True),PageBreak()]

page_title(story,'3 供电拓扑与上电顺序','当前 ZIP 工程已采用单颗 MP1584 方案。旧 U6、U7 不再存在。')
story += [Topology(),P('图 3  当前电源拓扑','CaptionCN'),make_table([
 ['器件','当前作用','说明'],['U2','MP1584EN-LF-Z 单颗 Buck','+5V 转公共 +3V3'],['R43','EN 分压下臂 47 kΩ','与 100 kΩ 上臂配合设定 EN 门限'],['D4','外部 bootstrap 二极管','+5V 到 BUCK_BST'],['C38','J12 输入侧去耦','位于 +3V3_EXT 输入侧'],['C39','+3V3 输出侧去耦','公共电源域输出去耦'],['U8','TPS22910A 系列负载开关','J12 反向电流阻断，不替代过流保护']],[31*mm,55*mm,87*mm]),Spacer(1,4*mm),P('首次上电建议顺序','H2CN'),P('- 断开 J3 外设、J11 数据线、TF 卡、扬声器和显示组件。\n- 检查 J2 极性和 J12/J2 互斥状态，先用限流电源空载上电。\n- 测量 +3V3 输出，再逐项接入外设。\n- 记录峰值电流、温升、纹波、上电时序和反向注入。','BodyCN'),P('峰值电流、温升、纹波和反向注入尚未实测。', 'WarnCN'),PageBreak()]

page_title(story,'4 J12 与 J13 接线','J12 是独立 3.3 V 输入，J13 是外接 INMP441 模块接口。')
story += [make_table([
 ['接口','脚位','网络','功能'],['J12','1','+3V3_EXT','独立 3.3 V 输入，经 U8 接入公共 +3V3'],['J12','2','GND','公共地'],['J13','1','+3V3','INMP441 模块供电，禁止接 5 V'],['J13','2','GND','模块共地'],['J13','3','IO15','I2S BCLK，同时占用 J7.5'],['J13','4','IO16','I2S WS/LRCLK，同时占用 J7.6'],['J13','5','IO17','I2S SD，同时占用 J7.7']],[24*mm,19*mm,38*mm,92*mm]),Spacer(1,5*mm),P('J13 是模块接口，不等同于已经焊接在 PCB 上的裸 MEMS 麦克风。录音、时钟、电平和音频并发仍需样板验证。','WarnCN'),P('J2 与 J12 必须互斥使用。错误的双电源并接或外部回供可能损坏稳压和负载开关。','BodyCN'),PageBreak()]

page_title(story,'5 USB Host、TF 和音频','这些接口在当前工程中保持连接，功能需要固件和实物共同验证。')
story += [make_table([
 ['模块','工程连接','使用限制'],['USB Host','J3、AP2171WG-7、USBLC6-2SC6','预算 500 mA，UVC、带宽、拔插恢复和并发待测'],['TF','J4 Slot 1 单线 3.3 V','GPIO38 作卡检测，读写和热插拔待测'],['功放','U4 NS4168、J5','8 Ω 桥接负载，两端均不得接地'],['音频输入','J13 INMP441','模块接口，GPIO15/16/17 与 J7 复用']],[33*mm,74*mm,66*mm]),Spacer(1,6*mm),P('USB 摄像头、TF 卡、录音、音频播放和并发工作均未完成实物功能测试。','WarnCN'),PageBreak()]

page_title(story,'6 显示、触摸和扩展','显示接口和触摸接口保留，J6 外接模块与 J9/J10 裸屏接口二选一。')
story += [make_table([
 ['接口','信号范围','注意事项'],['J6','SPI2、LCD 控制、3.3 V、GND','鸿讯 28005 模块使用 13 根错序线，禁止 14 针同序直插'],['J9','LCD 18P FPC','背面连接器，针序、触点面、厚度和背光额定值待核'],['J10','电容触摸 6P FPC','背面连接器，针序和排线参数待核'],['J7 / J8','GPIO 排针','电源和 GPIO 按引脚表使用，J13 会占用 J7.5-J7.7']],[33*mm,74*mm,66*mm]),Spacer(1,5*mm),P('裸屏的机械适配、背光电流、触摸驱动和外壳空间尚未通过实物确认。','WarnCN'),PageBreak()]

page_title(story,'7 PCB 走线与层叠总览','当前 ZIP 版本已重新布线，板级检查显示未布线为 0。')
story += [Image(str(assets/'Ptop.pdf'),width=0.1*mm,height=0.1*mm)] if False else []
story += [P('当前 PCB 使用双层铜层，走线和过孔数量如下。','BodyCN'),make_table([
 ['项目','数量或尺寸'],['板框','80 x 80 mm 名义尺寸，Gerber job 记录 80.05 x 80.05 mm'],['铜层','F.Cu 与 B.Cu'],['封装','109'],['走线段','1443'],['过孔','366'],['未布线','0'],['DRC','0 errors，22 warnings']],[55*mm,118*mm]),Spacer(1,6*mm),P('Gerber 和钻孔文件按当前 ZIP 的 `s31.kicad_pcb` 重新生成。生成物仍需板厂复核叠层、阻抗、孔径能力和 DRC warning。','WarnCN'),PageBreak()]

page_title(story,'8 原理图总览','原理图来自当前 ZIP 工程，网表检查通过。')
story += [Image(str(assets/'sch-1-crop.png'),width=174*mm,height=123*mm),P('图 4  当前原理图总览','CaptionCN'),make_table([
 ['检查项','结果'],['主控','ESP32-S31-WROOM-1-N16R16V'],['器件','105 components'],['网络','95 named nets / 112 XML nets / 17 NCs'],['J12','+3V3_EXT / GND'],['J13','+3V3 / GND / IO15 / IO16 / IO17'],['网表契约','check_nets.py 通过']],[45*mm,128*mm]),PageBreak()]

for start,end,title in [(1,21,'9 主控引脚 1-21'),(22,41,'10 主控引脚 22-41'),(42,61,'11 主控引脚 42-61')]:
    page_title(story,title,'以下网络名称来自当前 ZIP 工程 XML 网表。')
    rows=[['脚号','符号引脚','网络','状态']]
    for r in u1[start-1:end]:
        net=netlabel(r['网络'])
        rows.append([r['脚号'],r['符号引脚'],net,r['状态'] or '网表已连接'])
    story.append(make_table(rows,[18*mm,44*mm,55*mm,56*mm],True)); story.append(PageBreak())

page_title(story,'12 接口引脚速查','接口网络来自当前网表和逐针表。使用前还要核对排线和线束的实物针序。')
rows=[['接口','脚位','网络','用途']]
for ref in ['J1','J2','J3','J4','J5','J6','J7','J8','J9','J10','J11','J12','J13']:
    rs=[r for r in pins if r['位号']==ref]
    if ref in ('J12','J13'):
        for r in rs: rows.append([ref,r['脚号'],netlabel(r['网络']),r['信号或功能']])
    else:
        for r in rs[:min(len(rs),5)]: rows.append([ref,r['脚号'],netlabel(r['网络']),r['信号或功能']])
        if len(rs)>5: rows.append([ref,'...','...','其余脚位见 pins.csv'])
story += [make_table(rows,[23*mm,20*mm,45*mm,85*mm],True),PageBreak()]

page_title(story,'13 静态检查与制造输出','以下是对当前 ZIP 版本重新运行的结果。')
story += [make_table([
 ['检查','结果','说明'],['ERC','0 errors','KiCad 10.0.9，当前原理图'],['DRC','0 errors，22 warnings','KiCad 10.0.9，当前 PCB，0 未布线'],['网表契约','通过','105 components，95 named nets，112 XML nets，17 NCs'],['Gerber','已重新生成','F.Cu、B.Cu、阻焊、丝印、膏层、Edge.Cuts 等'],['钻孔','已重新生成','PTH 427 holes，NPTH 6 holes，分别输出'],['制造放行','未放行','需要板厂和样板评审']],[35*mm,48*mm,90*mm]),Spacer(1,5*mm),P('DRC warning 分类为 1 个孔间距、1 个库封装不一致、3 个 silk_over_copper、5 个 silk_overlap、9 个 dangling track 和 3 个 dangling via。这些 warning 已保留，不能写成“零问题”。','WarnCN'),PageBreak()]

page_title(story,'14 未实测事项与安全边界','本手册不替代样板测试和板厂制造审查。')
for item in ['峰值电流、负载瞬态、MP1584 温升和输出纹波','J12 反向注入、U8 压降和外部 3.3 V 输入保护','USB Host 供电、UVC 枚举、带宽和拔插恢复','TF 卡读写、卡检测、显示、触摸和裸屏机械适配','INMP441 录音、功放输出、扬声器负载和音频并发','Wi-Fi、Bluetooth、外设并发和整机上电','板厂叠层、阻抗、焊盘可制造性、孔径和装配空间']:
    story.append(P('- '+item,'BodyCN'))
story += [Spacer(1,4*mm),P('当前工程可以继续评审和修改，不能直接投板或下单。Gerber 和钻孔文件已经按 ZIP 版本生成，但它们不等同于板厂放行资料。','WarnCN')]

doc=SimpleDocTemplate(str(out),pagesize=A4,rightMargin=18*mm,leftMargin=18*mm,topMargin=16*mm,bottomMargin=19*mm,title='ESP32-S31 电路板用户手册 A2-EVT',author='S31 hardware project')
doc.build(story,onFirstPage=footer,onLaterPages=footer)
print(str(out),out.stat().st_size)

