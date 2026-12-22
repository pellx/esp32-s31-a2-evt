"""Assemble the S31 A2-EVT manual from rebuild-manual.ps1 exports.
Use rebuild-manual.ps1 to refresh the inputs and run this script.
Requires Windows fonts, reportlab and pymupdf.
"""
import csv
import json
import io
import os
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from reportlab.pdfgen.canvas import Canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.colors import HexColor
import pymupdf as pdf

D=Path(sys.argv[1])
out=Path(sys.argv[2])
project=Path(__file__).resolve().parent
preview='--preview' in sys.argv[3:]
revision='A2-EVT'
title='ESP32-S31 电路板用户手册 · '+revision
sheet=ET.parse(D/'s31.xml')
board=(project/'s31.kicad_pcb').read_text(encoding='utf-8')
stamp=sheet.findtext('design/sheet/title_block/date').replace('-','.')
version=sheet.findtext('design/tool').split()[-1]
nets={node.get('ref')+'.'+node.get('pin'):net.get('name')
      for net in sheet.findall('nets/net') for node in net.findall('node')}

def check(ok,message):
    if not ok:
        raise ValueError(message)

def netname(net):
    return 'NC' if net.startswith('unconnected') else net.lstrip('/')

# KiCad 10 stores each footprint's board-space anchor before any local properties.
def anchors():
    result={}
    for block in board.split('\n\t(footprint "')[1:]:
        ref=re.search(r'\(property "Reference" "([^"]+)"',block)
        if not ref or not re.fullmatch(r'J\d+|H[1-4]|SW[12]',ref[1]):
            continue
        at=re.search(r'\(at ([-.\d]+) ([-.\d]+)(?: ([-.\d]+))?\)',block)
        face=re.search(r'\(layer "([FB])\.Cu"\)',block)
        check(at and face and ref[1] not in result,'Check location for '+ref[1])
        result[ref[1]]=(float(at[1]),float(at[2]),float(at[3] or 0)%360,face[1])
    for ref,angle in dict(J3=270,J4=180,J6=0,J7=0,J8=0,J11=0).items():
        check(result[ref][2:]==(angle,'F'),'Check orientation of '+ref)
    check(result['J11'][0]>result['J4'][0] and abs(result['J11'][1]+3.675-165)<.05,
          'Review connector order and Type-C board edge')
    check(all(result[ref][3]=='B' for ref in ('J9','J10')),'Check FPC side')
    return result
locations=anchors()
check(locations['H2'][:2]==(160.93,155.14),'Check H2 position')
check(re.search(r'\(gr_rect\s+\(start 100 100\)\s+\(end 165 165\)[^\n]*(?:(?!\n\t\)).)*?\(layer "Edge.Cuts"\)',board,re.S),'Check board outline')
check(re.findall(r'\(\d+ "([^"]+\.Cu)" signal',board)==['F.Cu','B.Cu'],'Check layer stack')
def xy(ref):
    x,y=locations[ref][:2]
    return f'({x:g}, {y:g})'
def load_report(name):
    return json.loads((D/name).read_text(encoding='utf-8-sig'))
drc=load_report('board-drc.json')
n_drc,n_open,n_diff=[len(drc[k]) for k in ('violations','unconnected_items','schematic_parity')]
check(n_diff==0,'Board and schematic do not match')
check(preview or not (n_drc or n_open),'Incomplete PCB. Use -Preview for a marked test copy.')
for report in ('board-erc.json','module-erc.json'):
    check(not any(s['violations'] for s in load_report(report)['sheets']),report+' contains ERC findings')

# Use physical pin numbers, including alphanumeric connector contacts, never CSV offsets.
with (project/'pins.csv').open(encoding='utf-8-sig',newline='') as stream:
    reader=csv.reader(stream)
    header=next(reader)
    rows=list(reader)
index={(r[0],r[3]):r for r in rows}
check(len(index)==len(rows),'pins.csv contains duplicate pins')
def pin(ref,no):
    return index[ref,str(no)]
def port(ref,n):
    return [pin(ref,i) for i in range(1,n+1)]

# Check the revision and the connections that underlie the fixed diagrams and instructions.
def check_inputs():
    check(sheet.findtext('design/sheet/title_block/rev')==revision and
          f'(rev "{revision}")' in board,'Expected A2-EVT schematic and PCB')
    check(len(sheet.findall('components/comp'))==89 and len(nets)==365,'Check A2 parts and pins')
    check(set(index)=={tuple(k.split('.')) for k in nets if k.startswith(('U1.','J'))},
          'pins.csv must cover U1 and J1-J11 exactly')
    for r in rows:
        key=r[0]+'.'+r[3]
        check(key in nets and netname(nets[key])==netname(r[8]),'Regenerate pins.csv for '+key)
    for ref,count in [('U1',61),('J1',3),('J2',2),('J3',5),('J4',11),('J5',2),
                      ('J6',14),('J7',14),('J8',16),('J9',18),('J10',6),('J11',17)]:
        check(sum(r[0]==ref for r in rows)==count,'Unexpected pin count for '+ref)
    for signal,pads in {
        '+5V':'J2.1 U2.3 U6.3 U7.3',
        'GND':'J2.2 U2.1 U6.1 U7.1 J9.1 J9.8 J10.6 J11.A1 J11.B1 J11.A12 J11.B12 J11.SH',
        '+3V3':'U2.2 U1.2 J7.1 J8.1',
        '+3V3_SD_LCD':'U6.2 J4.4 R14.1 J6.1 J9.9 J9.10 J10.1',
        '+3V3_AUD':'U7.2 U4.6',
        'PROG_VBUS':'J11.A4 J11.B4 J11.A9 J11.B9 U5.16',
        'PROG_CC1':'J11.A5','PROG_CC2':'J11.B5',
        'PROG_D+':'J11.A6 J11.B6 U5.5','PROG_D-':'J11.A7 J11.B7 U5.6',
        'NC':'J11.A8 J11.B8 J9.15 J9.16 J9.17 J9.18',
        'IO20':'J9.3 J6.8 R27.2','LCD_CK0':'U1.15 R27.1',
        'IO25':'J9.2','IO24':'J9.4','IO23':'J9.5','IO21':'J9.6','IO22':'J9.7',
        'IO9':'J10.2','IO8':'J10.3','IO11':'J10.4','IO10':'J10.5',
    }.items():
        for key in pads.split():
            check(netname(nets[key])==signal,f'{key} expected {signal}, found {nets[key]}')
    values={part.get('ref'):part.findtext('value') for part in sheet.findall('components/comp')}
    for ref,match in [('U2','AMS1117-3.3'),('U6','AMS1117-3.3'),('U7','AMS1117-3.3'),('U5','CH340C')]:
        check(match in values[ref],f'Check {ref} in manual')
    for ref in ('R40','R41','R42'):
        check(re.fullmatch(r'301(?:R|Ω|ohm)?',values[ref],re.I),f'Check bleeder current for {ref}')
check_inputs()

for name,font in [('cn','Deng'),('bd','Dengb'),('en','arial'),('eb','arialbd')]:
    pdfmetrics.registerFont(TTFont(name,os.path.join(os.environ.get('WINDIR','C:/Windows'),'Fonts',font+'.ttf')))
W,H=595,842
navy='#102C3A'
teal='#006C67'
ink='#233F4B'
muted='#45606F'
line='#CDDCE0'
pale='#EDF5F4'
warm='#FFF1DD'
rust='#8E411B'
white='#FFFFFF'
gold='#FFBE61'
mem=io.BytesIO()
c=Canvas(mem,pagesize=(W,H))
c.setTitle(title)
titles=['封面与目录','板面与接口定位','供电与首次启动','USB 主机与麦克风','存储与扬声器','扩展、显示与无线','正面铜层与丝印','背面铜层与丝印','完整原理图','主控引脚 01–21','主控引脚 22–41','主控引脚 42–61','接口 J1–J5','排针 J6–J8','验收与故障排查']
titles += ['鸿讯 28005 模块接线','28005 电容款接口参考原理图']
titles += ['J9 与 J10 裸屏接口','J11 Type-C 串口烧录','三路 3.3 V 供电核算']
total=len(titles)
def box(x,y,w,h,col):
    c.setFillColor(HexColor(col));c.rect(x,H-y-h,w,h,stroke=0,fill=1)
def text(x,y,v,size=10,col=ink,font='cn',right=False):
    v=str(v).replace('−','-')
    width=pdfmetrics.stringWidth(v,font,size)
    assert x-width>=-1 if right else x+width<W+1,(x,y,v,width)
    c.setFillColor(HexColor(col));c.setFont(font,size)
    (c.drawRightString if right else c.drawString)(x,H-y,v)
def pic(name,x,y,w,h):
    c.drawImage(str(D/(name+'.png')),x,H-y-h,w,h,mask='auto',preserveAspectRatio=True,anchor='c')
def flow(x,y,msg,w=500,sz=11,lead=18,col=ink,font='cn'):
    s=''
    for ch in re.findall(r'[a-zA-Z0-9+_.Ωµ/×°%-]+|\n|.',msg):
        if ch=='\n' or (pdfmetrics.stringWidth(s+ch,font,sz)>w and ch not in '，。；、）！'):
            text(x,y,s.rstrip(),sz,col,font);y+=lead;s=''
            if ch=='\n':continue
        if ch!=' ' or s:s+=ch
    if s:text(x,y,s,sz,col,font)
    return y
def page(i,label,tag,desc):
    box(0,0,W,6,teal)
    text(38,34,'ESP32-S31     /     '+tag,9,teal,'eb')
    text(557,34,revision+'     /     '+stamp,9,muted,'eb',True)
    text(38,81,label,26,navy,'bd')
    text(39,108,desc,10.7,muted)
    box(38,124,519,1,line)
    box(38,796,519,.7,line)
    text(38,818,'工程验证版    /    未经实物验证，禁止直接投板',9,rust,'bd')
    text(557,818,f'S31     •     {i:02d}  /  {total}',9,muted,'eb',True)
def sub(y,v):
    box(38,y-12,4,15,teal);text(50,y,v,14,navy,'bd')
def note(y,title,msg,h=77):
    box(38,y,519,h,warm)
    text(51,y+21,title,11.5,rust,'bd')
    end=flow(51,y+41,msg,483,10.4,15,rust)
    assert end<y+h-3,(end,title)
def table(y,heads,values,widths,ht=26,sz=10):
    assert sum(widths)==519 and y+ht*(len(values)+1)<794
    for n,row in enumerate([heads]+values):
        assert len(row)==len(widths),row
        top=y+ht*n
        box(38,top,519,ht,navy if not n else (pale if n%2 else '#FAFCFC'))
        x=38
        for j,(v,w) in enumerate(zip(row,widths)):
            a=sz if n else max(9,sz-.2)
            font='bd' if not n or j==0 else 'cn'
            while pdfmetrics.stringWidth(str(v),font,a)>w-12:a-=.2
            assert a>=7.3,(row,v,a,w)
            text(x+6,top+ht*.5+a*.35,v,a,white if not n else (teal if j==0 else ink),font)
            x+=w
    return y+ht*(len(values)+1)
def block(y,title,msg):
    sub(y,title)
    return flow(39,y+26,msg,507,11,19)
def end():c.showPage()

box(0,0,W,519,navy)
box(37,43,41,4,gold)
text(37,77,'S31    /    HARDWARE     +     INTERFACES',11,'#8ACFC3','eb')
text(37,132,'ESP32-S31',37,white,'eb')
text(38,172,'电路板用户手册',26,white,'bd')
text(40,208,'ESP32-S31-WROOM-1-N16R16V',10.4,'#C4DADF','en')
pic('front',238,126,352,382)
for i,(a,b) in enumerate([(revision,'临时板预览 · 布线未完成' if preview else '工程验证版'),('65 × 65 mm','双层板  /  板厚 1.6 mm'),('38 GPIO','三组排针  /  部分与屏共用')]):
    y=277+i*67
    text(39,y,a,17,white,'eb')
    text(39,y+20,b,10,'#BFDBDF')
text(39,493,f'{stamp}     /     KiCad {version}     /     01 of {total}',10,'#C0D6DB','eb')
text(38,552,'使用与查图',16,navy,'bd')
toc=[(2,'板面与接口定位'),(3,'供电与首次启动'),(4,'USB 主机与麦克风'),
     (5,'存储与扬声器'),(6,'扩展、显示与无线'),(7,'正反面 PCB 图'),
     (9,'完整主板原理图'),(10,'主控 61 脚对照'),(13,'接口与排针表'),
     (15,'验收与故障排查'),(16,'28005 模块接线'),(17,'模块接口参考图'),
     (18,'裸屏与触摸排线'),(19,'Type-C 串口烧录'),(20,'三路稳压核算')]
links=[]
for j,(n,v) in enumerate(toc):
    x=39+175*(j//5)
    y=582+23*(j%5)
    text(x,y,'%02d'%n,10,teal,'eb')
    text(x+25,y,v,10.8,ink,'bd')
    links.append((pdf.Rect(x,y-16,x+165,y+5),n))
note(704,'上电前先读第 3 页，烧录步骤见第 19 页',
     '主板由 J2 外接 5 V 供电。J11 接电脑，J3 接 USB 外设。三路 3.3 V 稳压输出严禁并接。裸屏与鸿讯模块二选一，排线方向和背光额定值尚待核实。禁止直接投板。',84)
end()

page(2,'板面与接口定位','BOARD MAP','正面观察时，天线朝上、USB-A 在左。下边从左到右依次可见 TF 卡口和 Type-C 烧录口。')
for x,name,caption in [(32,'front','正面   /   元件与接口'),(298,'back','背面   /   翻转后从板底观察')]:
    box(x+6,140,253,243,'#EFF4F3')
    pic(name,x+6,140,253,243)
    text(x+16,401,caption,10.7,teal,'bd')
table(417,['位号','用途','接线与定位'],[
['J1   /   上边','UART0 调试','1 TX、2 RX、3 GND，与 J11 共用串口'],
['J2   /   左下','稳压 5 V 输入','1 接 +5 V，2 接地。先核对线束极性'],
['J3','USB-A 主机','左侧开口，接麦克风等 USB 外设'],
['J4','microSD','下边插拔，避开 Type-C 插头和线缆'],
['J5   /   左侧','8 Ω 扬声器','1 正、2 负，两端均不得接地'],
['J6–J8','2.54 mm 排针','各排从 1 脚计数，电源分区见第 14 页'],
['J9 / J10','18 针液晶 / 6 针触摸','背面排线座，与 J6 外接模块二选一。J10.6 为 GND'],
['J11','Type-C 烧录',f"板下边，封装原点 {xy('J11')} mm"],
['SW1 / SW2','复位 / 启动模式',f"EN {xy('SW1')}，BOOT {xy('SW2')} mm"]], [78,154,287],26,10.2)
sub(708,'安装与开孔')
flow(39,732,'按 KiCad 正面坐标定位，单位为 mm。孔中心为 '+ '、'.join(ref+xy(ref) for ref in ('H1','H2','H3','H4'))+'。四个 Ø2.70 mm 非金属化安装孔配 M2.5 绝缘紧固件。图中含简化模型，开孔前请对照机械图试装插头、排线和支柱。',515,10.2,16)
end()

page(3,'供电与首次启动','POWER   /   START-UP','J2 是主板的 5 V 输入。J11 用于串口烧录，J3 是受控的主机输出。三者不可互换。')
block(156,'先断电核对 J2','J2 为 JST B2P-VH，1 脚接稳压 +5 V，2 脚接 GND。建议使用 5 V、3 A 或更大容量的可限流电源。容量用于留出余量，首次空载检查应从低限流开始。')
table(227,['支路','用途','负载预留','检查位置'],[
['U2   +3V3','主控模组','600 mA','U1.2、J7.1、J8.1'],
['U6   +3V3_SD_LCD','TF / 显示及触摸','300 + 200 mA','J4.4、J6.1、J9.9、J10.1'],
['U7   +3V3_AUD','音频功放','450 mA','U4.6、C15 正端'],
['J3   HOST_5V','USB 外设','500 mA','使能后测 J3.1 对 J3.4']], [132,117,104,166],30,10.2)
flow(39,404,'三路 3.3 V 负载预留共 1.55 A。再计泄放电阻和 USB 外设，J2 约需 2.08 A，尚未计入稳压器静态电流、其他逻辑和扩展负载。并发功耗及温升核算见第 20 页。',512)
sub(473,'首次上电顺序')
for j,(a,b) in enumerate([
    ('01   断电','关闭 J3 并拔除 USB 外设，再拔下 J11、TF 卡、扬声器及显示组件。断开 J2，确认 VBUS 放电，检查输入极性、各路对地电阻和输出之间有无短路。'),
    ('02   空载','给 J2 限流上电。分别测 U2、U6、U7 的 2 脚对地电压，确认各约为 3.3 V。J3 应默认关闭。若持续限流、异常发热或电压异常，立即断电。'),
    ('03   烧录','电源稳定后，用数据线连接 J11，按第 19 页手动进入下载模式。断电后再接外设，逐项启用，最后验证并发负载。')]):
    y=505+j*61
    text(40,y,a,11,teal,'bd')
    flow(129,y,b,422,10.6,17)
note(704,'只共地，三路输出禁止并联','J6.1 属于 U6 支路，J7.1 和 J8.1 属于 U2 支路。杜邦线、转接板和仪器都不能把不同稳压器的输出连在一起。禁止从扩展排针或 J3 向主板回供电。',80)
end()

page(4,'USB 主机与麦克风','USB HOST','J3 只有一个外设口。USB 麦克风与其他设备在同一端口换插，均需要配套固件。')
block(157,'启用主机与电源保护','确认供电正常后再启用 GPIO4。AP2171WG-7 输出 HOST_5V，GPIO5 接低有效故障信号。出现故障时关闭 GPIO4、记录状态并排除过载，确认外设和开关已恢复后再使能。D1 负责静电防护。')
table(231,['项目','当前设计','验收边界'],[
['数据极性','J3.2 为 D-，J3.3 为 D+','分别经 R6、R7 接 U1.54、U1.55'],
['主机供电','J3.1 对 J3.4 测 VBUS','分别记录空载、插入瞬间和持续负载电压'],
['主机保护','GPIO5 为低时停用输出','排查短路、浪涌和开关温升，再恢复供电'],
['端口电流','预算上限 500 mA','不能用开关的过流门限代替额定值']], [90,183,246],29,10)
block(407,'固件要求','使用支持 esp32s31 的 ESP-IDF、USB Host Library 和适配的 UAC 与 HID 类驱动。初始化内置 OTG PHY，并持续处理主机事件。首测选 UAC 1.0 麦克风及低功耗 HID 键盘。兼容范围以具体设备、供电和描述符为准。')
block(505,'建议分三步验证','1    枚举麦克风，记录 VID/PID、等时输入端点及采样格式。录制 30 秒已知语音到 TF，播放并核对时长、帧数和声音。\n2    停止后拔插及录音中拔插各做恢复测试，目标连续 5 轮重新枚举和录音。\n3    替换为键盘，检查按下和松开报告，再换回麦克风复录。三项目前均待实测。')
note(653,'禁止主机对接和外部回供','J3 禁止接双 A 线、电脑主机或会主动回送 VBUS 的外设。关断保护有条件，不能保证使能时阻断倒灌。断电后先移除外设并确认 VBUS 已放电，再恢复 J2 输入。',91)
flow(39,773,'J11 由电脑驱动，J3 由主板驱动。两组数据线分别复核回流路径、差分阻抗及信号质量。',511,9.6,15,muted)
end()
page(5,'存储与扬声器','SDMMC   /   I2S','J4 接 microSD，J5 接桥接扬声器。外接麦克风使用 J3，本版没有板载麦克风。')
note(144,'挂载前务必锁定 Slot 1 和单线模式','每次初始化和重试都明确指定 Slot 1、位宽 1、3.3 V。GPIO38 始终配置为输入。若启用四线，驱动可能将 GPIO38 配成输出，与经 R26 接地的插卡检测信号冲突。',87)
sub(267,'J4 从下方插入')
table(285,['信号','连接','用途'],[
['D0 / CMD','GPIO35 / GPIO40','数据和命令，10 kΩ 上拉'],
['CLK','GPIO39 经 R8 串联 22 Ω','低速初始化，再逐步验证读写'],
['CD','GPIO38 经 R26，R14 上拉','R14 接 +3V3_SD_LCD，插卡约 0.30 V'],
['DAT1–3','仅上拉','禁用四线和 1.8 V 切换']], [100,185,234],27)
flow(39,445,'断电按卡座键位插卡，不能强推。首测使用已备份的卡，关闭挂载失败自动格式化。先验证写入、关闭、卸载和重读，文件一致后再录音。写入时勿拔卡或断电。拔卡前停止录放，排空缓冲并卸载。',509)
block(520,'J5 连接一只 8 Ω 无源扬声器','J5.1 为 VoP，J5.2 为 VoN。两端均为开关输出，不得接地、共用负端或接普通示波器地夹。NS4168 使用 3.3 V，实际功率待测。核对 C15 极性和焊盘，待原厂确认 U4 裸露焊盘接地要求。')
block(620,'I²S 播放与联合试验','GPIO1 输出 BCLK，GPIO6 输出 LRCLK，GPIO0 输出数据。先用 48 kHz 标准 I²S，左右槽各 16 位，BCLK 为 1.536 MHz。先送零，再将 GPIO7 拉高选择右声道，小音量试播。关断先送零再将 GPIO7 拉低。\n录音和播放使用独立缓冲与不同文件，记录 USB 丢帧、播放欠载和写卡延迟，再加入 Wi-Fi 流量重测。')
end()

page(6,'扩展、显示与无线','EXPANSION   /   RADIO','先按位号找到排针，再从方焊盘 1 脚开始计数。丝印数字表示 GPIO 编号。')
block(155,'三组排针分属两路电源','首脚输出 3.3 V，末脚接地。J6.1 来自 +3V3_SD_LCD，J7.1、J8.1 来自 +3V3。两路禁止相连。GPIO 仅接 3.3 V 逻辑，禁止输入 5 V 或通过排针反向供电。')
table(228,['接口','信号范围','使用提示'],[
['J6','GPIO2、3、8–11、20–25','显示接入后，除 GPIO3 外均由屏幕使用'],
['J7','GPIO12–19、48–51','开启复用功能前先核对固件资源'],
['J8','GPIO33、34、42–47、52–57','33、34 涉及 USB 调试，54–57 涉及 JTAG']], [61,192,266],29,10)
sub(379,'2.8 寸显示与电容触摸')
flow(39,405,'外接模块用鸿讯 28005 电容款。模块为 3.3 V、240 × 320、四线 SPI 和 FT6336U 触摸。按实物选用 ST7789V 或 ILI9341V 初始化程序。整模块单独固定，线束避开天线。',512)
note(458,'两种接法共用信号，一次只接一种','整模块按第 16 页用 13 根跳线接 J6，主板 J9、J10 均留空。第 17 页仅为模块内部参考图。裸屏方案使用主板 J9 和 J10，先按第 18 页核对两条排线，禁止同时接模块。',87)
block(584,'Wi-Fi 与天线','模组天线位于板上边。保持天线周围远离金属外壳、电池、屏框和线束。装壳前后分别测试扫描、连接、吞吐及连续传输下的电源跌落。')
block(683,'机械约束','采用绝缘螺钉和绝缘支柱，头部外径不超过 5.5 mm。重点试装 H4 与 J6 插壳、H2 与 J11 插头。检查背面零件、稳压器散热片与机壳间隙，禁止金属件跨接不同电源。')
end()

for i,side,desc in [(7,'正面','正视元件面，USB-A 向左，排针 1 脚在上。红色表示顶层铜。'),(8,'背面','从背面观察，天线仍在上方，USB-A 在右。蓝色表示底层铜。')]:
    page(i,side+'铜层与丝印','PCB    /    '+('FRONT' if i==7 else 'BACK'),desc)
    box(38,148,519,536,'#F2F6F7')
    text(38,716,'65 × 65 mm     /     '+('F.Cu   +   F.Silkscreen' if i==7 else 'B.Cu   +   B.Silkscreen'),13,teal,'eb')
    flow(38,743,('U1 天线朝上，J3 向左。J4 与 J11 向下，靠右的 J11 是 Type-C 烧录口。' if i==7 else '背面图已镜像，J11 位于 J4 左侧。按丝印和方焊盘定位，勿按正视图左右顺序接线。')+' 图纸按页面缩放，制板以重新审批的工程数据为准。',516,10.4,17)
    end()

def grid(i,part,rs):
    page(i,part,'PINOUT    /    '+str(i-9).zfill(2),'脚号按元件定义。方向以主控或板端为准，网络名与原理图一致。NC 表示载板无外部连接。')
    data=[]
    for r in rs:
        f,no,name,io,net=r[0],r[3],r[5],r[6],r[8]
        if netname(net)=='NC':net='NC'
        if f=='U1':dest=' / '.join(r[9].split('、')[:2]) if net not in ('GND','+3V3','NC') else {'GND':'公共地','+3V3':'稳压输出','NC':'绑带保留'}[net]
        else:dest=r[7]
        if f=='U1' and no=='41':dest='九块中心地焊盘'
        data.append([f+'.'+no,name,io,net,dest])
    y=table(146,['引脚','功能','方向','网络','对端示例' if i!=13 else '电平或用途'],data,[54,151,80,99,135],23.65 if i==13 else 25.3,9.7)
    desc={10:'GPIO36 采用模组内部上拉。不得通过外部器件改变电源电压选择绑带。',11:'GPIO37 由 R16 上拉。GPIO60 保持高电平，GPIO61 由 BOOT 控制。',12:'模组 54、55 脚为专用 USB D−、D+。请区别模组脚号与 GPIO 编号。',13:'SH 表示屏蔽壳。J4.9 插卡时接通 J4.10。J5 两端悬浮驱动，禁止接地。'}[i]
    flow(38,y+26,desc,518,10.4,16,navy,'bd')
    flow(38,y+57,'完整同网端点、串联器件和逐脚来源见随工程提供的 pins.csv。信号按 3.3 V 域使用，专用 USB 和音频输出应遵循对应接口要求。',517,9.7,15,muted)
    end()
for i,a,b in [(10,1,21),(11,22,41),(12,42,61)]:
    grid(i,'U1 主控引脚  /  %02d–%02d'%(a,b),[pin('U1',j) for j in range(a,b+1)])
ports=port('J1',3)+port('J2',2)+port('J3',4)+[pin('J3','SH')]+port('J4',10)+[pin('J4','SH')]+port('J5',2)
grid(13,'J1–J5 接口逐针表',ports)
page(14,'J6–J8 扩展排针','PINOUT    /    05','从各自的 1 脚向下数。括号内为 U1 的物理脚号，空白位置表示该排没有此针。')
def label(ref,no):
    if (ref,str(no)) not in index:return ''
    row=pin(ref,no)
    if no==1 or row[8]=='GND':return row[8]
    # J6.8 reaches U1 through R27. Other pins can also share a net with FPCs and pulls.
    endpoints=re.findall(r'\bU1\.(\d+)',row[9]) or re.findall(r'\bU1\.(\d+)',row[10])
    check(len(endpoints)==1,'Check U1 mapping for %s.%s'%(ref,no))
    return netname(row[8]).replace('IO','GPIO')+'    ('+endpoints[0]+')'
table(143,['排针脚号','J6    /    SPI2、GPIO','J7    /    GPIO','J8    /    GPIO'],[[i]+[label(f,i) for f in ['J6','J7','J8']] for i in range(1,17)],[78,147,147,147],27.4,10.6)
block(644,'共享信号与复用限制','J6.8 经 R27 到 U1.15，J6.8–13 为显示时钟、MOSI、MISO、片选、DC 和复位。J8 的 GPIO33、34 改作普通 GPIO 前先确认 USB Serial/JTAG 状态。启用引脚 JTAG 时预留 GPIO54–57。')
note(720,'禁止把 J6.1 与 J7.1 或 J8.1 相连','三个首脚均为 3.3 V 输出。J6.1 由 U6 供电，J7.1 与 J8.1 由 U2 供电，电源不可跨接。',61)
end()

page(15,'验收与故障排查','VERIFICATION','主板与模块参考图分别运行 ERC。静态检查以同版报告为准，实物与固件均待验证。')
table(146,['检查对象','核对方式','检查范围'],[
['原理图 / PCB','ERC 两图均为 0',f'DRC 违规 {n_drc}，未连接 {n_open}，图板差异 {n_diff}'],
['逐针表',f'89 件 / {len(rows)} 行','U1、J1–J11 与导出网表核对，外部跳线另查'],
['烧录与启动','待实测','正反插、手动下载、复位和单独拔除 J11'],
['显示与触摸','待核图 / 试装','排线触点、首脚、背光限流及模块错序线'],
['电源与 Wi-Fi','待实测','三路电压、热稳态、射频和掉电恢复'],
['USB 主机','待实测','供电、过载保护、麦克风、重插及 HID 换插'],
['音频与 TF','待确认 / 待测','功放裸焊盘、8 Ω 放音、读写及联合负载']], [116,120,283],29,10.1)
sub(417,'常见问题与检查顺序')
for i,(a,b) in enumerate([('无法下载','确认 J2 供电、J11 数据线与串口。断开 J1 外接驱动，按第 19 页重试。'),('USB 无响应','查 GPIO4、GPIO5 和 VBUS，再看设备描述符与驱动事件。禁止外接电源回灌。'),('卡无法挂载','先断电查插卡方向。确认 GPIO38 为输入、Slot 1、单线模式及 3.3 V。'),('扬声器无声','核对 GPIO7 和右声道数据。断电检查两根扬声器线，禁止接地试音。')]):
    y=444+i*41
    text(40,y,a,10.7,teal,'bd')
    flow(149,y,b,400,10.5,16)
note(614,'检查范围','主板 DRC 不覆盖外部跳线、阻抗和实际回流质量。模块图按鸿讯 28005 V1.1 第 3、4 页核对，未提供可生产的转接板。固件、接线和实物均待测试。',83)
flow(39,726,'资料索引    乐鑫模组规格书 v0.5、Molex SD-104031-001 Rev B2、NS4168 V1.2 / V1.3、AP2171 DS31564。详见 pins.csv、bom.csv 及 validation 目录内的原始资料链接。',508,9.6,16,muted)
end()
page(16,'鸿讯 28005 电容模块接线','DISPLAY    /    HARNESS','从模块 J1 的方焊盘 VCC 开始数。主板接 J6，主板 J1 是串口。下表的方向相对主板。')
with (project/'validation/hx28005/j1-j6.csv').open(encoding='utf-8-sig',newline='') as f:
    harness=list(csv.reader(f))[1:]
check([r[2] for r in harness]=='1 14 11 13 12 9 8 2 10 4 6 5 - 7'.split(),'Check module wiring')
check([r[0] for r in harness]==list(map(str,range(1,15))),'Check module J1 pin order')
wiring=[]
for jack,name,j6,net,mode,tip in harness:
    if j6!='-':check(index['J6',j6][8]==net,'Check mainboard J6.'+j6+' in j1-j6.csv')
    wiring.append([jack,name,j6,net.replace('/IO','GPIO'),mode,tip])
table(141,['模块 J1','信号','主板 J6','主板网络','方向','接线说明'],wiring,[55,65,57,102,71,169],24,10.2)
note(516,'共 13 根线，禁止两排针同序直插','断电，主板 J9、J10 留空。模块 J1.1 只接 J6.1，禁止再接 J7.1、J8.1 或 5 V。模块 J1.2 接 J6.14 地。模块 J1.13、主板 J6.3 和模块 SD 口均不接。',78)
sub(627,'首次联调')
flow(39,652,'限流上电，片选置高，背光置低。确认主板 4.7 kΩ 与模块 10 kΩ 的 I²C 上拉并联后电平和上升时间合格。分别复位显示和触摸，检查纯色画面、中断和四角坐标。',510)
flow(39,706,'GPIO2 只接模块 LED 控制端。全亮刷新并写卡时测 J6.1 至模块 J1.1 的压降与峰值。200 mA 为显示预留。第 17 页的 +3V3 是模块本地电源名，对应主板 +3V3_SD_LCD。',510)
text(39,773,'依据    鸿讯电子 28005 V1.1  第 1–5 页    /    仅适用带转接板的 FT6336U 电容款',9.6,teal,'bd')
end()

# The two native KiCad drawings are inserted as pages 9 and 17 below.
page(18,'裸屏与电容触摸排线','DISPLAY    /    DUAL FPC','主板 J9 接液晶，J10 接独立电容触摸。以下按板端脚号查线，表格左右位置不表示排线朝向。')
sub(153,'J9    /    18 针液晶与背光')
lcd=[
    ('GND','公共地'),('RESET','GPIO25'),('SCK','GPIO20 经 R27'),
    ('DC','GPIO24'),('CS','GPIO23'),('MOSI','GPIO21'),('MISO','GPIO22'),
    ('GND','公共地'),('VCC','+3V3_SD_LCD'),('LEDA','+3V3_SD_LCD'),
    ('LEDK1','经 R21 到 Q1'),('LEDK2','经 R22 到 Q1'),('LEDK3','经 R23 到 Q1'),('LEDK4','经 R24 到 Q1'),
    ('X-','NC，留空'),('Y-','NC，留空'),('X+','NC，留空'),('Y+','NC，留空')]
table(170,['脚号','信号','板端连接','脚号','信号','板端连接'],
      [[i+1,*lcd[i],i+10,*lcd[i+9]] for i in range(9)],[47,76,136,47,76,137],23.5,10)
sub(437,'J10    /    6 针电容触摸')
table(454,['1   VCC','2   SDA','3   SCL','4   INT','5   RESET','6   GND'],
      [['+3V3_SD_LCD','GPIO9','GPIO8','GPIO11','GPIO10','公共地']],[114,81,81,81,87,75],26,10.2)
flow(39,531,'J9.15–18 对应参考图中的电阻触摸电极，在本板留空。电容触摸走 J10，SDA 和 SCL 各有 4.7 kΩ 上拉。先用 100 kHz 核对波形，再检查中断、复位和坐标。',511,10.6,17)
sub(592,'背光控制与限流')
flow(39,618,'GPIO2 经 R19 控制 Q1，默认关断，高电平开启。J9.10 为背光正端，四路负端各串 150 Ω 再接 Q1。上电前核对极性、正向压降及允许电流，不可照搬模块第 17 页的并联接法。',512,10.6,17)
note(683,'先核图，再插屏    /    与 J6 整模块互斥',
     '0.50 mm 下接式座为试配。逐一核实发货料号、1 脚、触点面、厚度、折弯和两座间距。J9 首脚方向与鸿讯模块背面图相反，可能需要转接。针序和背光参数未确认前禁止接屏。插拔前断开 J2 和 J11。',99)
end()

page(19,'Type-C 串口烧录','PROGRAMMING    /    UART0','J11 在下边靠右，使用支持数据传输的 Type-C 线接电脑。J2 必须另接稳压 5 V 电源。')
sub(155,'J11 接口与电源边界')
table(174,['J11 触点','信号','板端连接'],[
['A4、A9、B4、B9','PROG_VBUS','仅供烧录侧，未接 J2 的 +5V 或 J3 的 HOST_5V'],
['A6 / B6','D+','经 D2 静电保护接 U5.5'],
['A7 / B7','D-','经 D2 静电保护接 U5.6'],
['A5 / B5','CC1 / CC2','各经独立 5.1 kΩ 电阻下拉至地'],
['A8 / B8','SBU1 / SBU2','本板留空'],
['A1、A12、B1、B12、SH','GND','与主板共地，无电气隔离']], [136,101,282],24,9.9)
flow(39,367,'J11 的 VBUS 给 U5 CH340C 和 U50 的 A 侧供电。U50 TXU0202 的 B 侧由主控 +3V3 供电。U5 的 TXD 经过电平转换和 R32 到 GPIO59，GPIO58 的发送信号经 R3 和 U50 回到 U5 的 RXD。',514,10.6,17)
sub(440,'手动进入下载模式    /    无 DTR、RTS 自动复位')
for i,(step,msg) in enumerate([
    ('接电与连线','断开 J1 外部串口。先给 J2 供电，再接 J11。确认电脑出现 CH340 串口，必要时安装对应驱动。'),
    ('进入下载','按住 SW2（BOOT），按下再松开 SW1（EN / RESET）。继续按住 BOOT 约 0.1 秒，再松开。保持 GPIO60 高电平。'),
    ('写入与校验','选择支持 ESP32-S31 的烧录工具、对应串口和匹配固件，关闭自动复位。开始写入，等待校验完成。'),
    ('复位运行','保持 BOOT 松开，轻按 SW1，查看串口启动日志。分别验证 Type-C 两个插入方向和拔除 J11 后的独立运行。')]):
    y=472+i*55
    text(39,y,f'{i+1:02d}   '+step,10.9,teal,'bd')
    flow(146,y,msg,405,10.5,16)
note(701,'J1 与 J11 共用 UART0，禁止同时驱动',
     '外接调试前拔掉 J11。J1.1 是 TX，J1.2 是 RX，J1.3 是 GND。仅用 3.3 V 逻辑，收发交叉并共地，勿接适配器电源、5 V 逻辑或 RS-232 电平。',82)
end()

page(20,'三路 3.3 V 供电核算','POWER    /    THERMAL','U2、U6、U7 均为 AMS1117-3.3。以下按 J2 输入 5.0 V、稳压输出 3.3 V 计算，未实测。')
sub(154,'各路并发负载与压差耗散')
table(173,['稳压器与输出','负载预留','含泄放电流','压差耗散'],[
['U2    +3V3','主控 600 mA','611 mA','1.04 W'],
['U6    +3V3_SD_LCD','TF 300 + 显示 200 mA','511 mA','0.87 W'],
['U7    +3V3_AUD','功放 450 mA','461 mA','0.78 W'],
['合计','1,550 mA','1,583 mA','2.69 W']], [143,156,118,102],26.5,10.2)
flow(39,331,'R40、R41、R42 各为 301 Ω，每路另计 3.3 V / 301 Ω ≈ 11 mA。表中功耗按 (5.0 − 3.3) V × 输出电流估算。计算稳压器总耗散时，每路还要加上输入电压乘以静态电流。',513,10.5,17)
sub(406,'J2 输入电流')
box(38,423,519,61,pale)
text(51,448,'1.583 A    +    0.500 A    =    2.083 A',16,teal,'eb')
text(51,471,'三路稳压负载                J3 外设预算                  J2 小计，尚需预留余量',10,ink,'bd')
flow(39,508,'若各路静态电流为 5 mA，U2、U6 各多带 5 mA，J2 约需 2.108 A，三路共耗散约 2.78 W。建议 5 V / 3 A，另核浪涌、线损和扩展负载。J11 单独计算。',512,10.6,17)
sub(573,'实测温升与供电顺序')
flow(39,599,'先分路加载，再同时运行 Wi-Fi、全亮刷新、写卡、放音和 USB 麦克风。记录环境温度、三路输出纹波、峰值、稳压器温度和热稳定时间。用实际铜面积和散热条件估算结温，异常升温或跌压时停机。',512,10.5,17)
flow(39,662,'核对 C31–C33 的极性、有效容量和 ESR。检查上电与关断过程中各路的时序，避免信号线给未供电的支路反向供电。',510,10.5,17)
note(709,'SOT-223 的散热片带电，禁止共用输出铜皮',
     '字面朝上、引脚朝下时，1 脚接地，2 脚及散热片接本路输出，3 脚接 +5 V。三路共地，输出彼此独立。禁止将散热片接地或用导电散热件短接。',76)
end()
c.save()
doc=pdf.open(stream=mem.getvalue(),filetype='pdf')
for i,fname in enumerate(('Ptop.pdf','Pbottom.pdf')):
    with pdf.open(D/fname) as layers:
        check(len(layers)==1,fname)
        # Use the plotted vector bounds, including in KiCad's mirrored bottom view.
        extent=pdf.Rect()
        for path in layers[0].get_drawings():
            extent|=path['rect']+(-.1,-.1,.1,.1)
        check(abs(extent.width*25.4/72-65)<.2 and abs(extent.height*25.4/72-65)<.2,
              f'Check the 65 x 65 mm outline and layer export in {fname}: {extent}')
        doc[6+i].show_pdf_page(pdf.Rect(44,154,551,678),layers,0,clip=extent+(-2,-2,2,2))

# Insert original vector sheets at native size, including the custom-height main schematic.
for num,fname,tag in [(9,'sch.pdf','ESP32-S31    /    SCHEMATIC'),
                      (17,'hx28005.pdf','HONGXUN 28005    /    CAPACITIVE OPTION    /    REFERENCE ONLY')]:
    with pdf.open(D/fname) as sheet_pdf:
        check(len(sheet_pdf)==1,fname)
        doc.insert_pdf(sheet_pdf,start_at=num-1)
        drawing=doc[num-1]
        check(drawing.rect==sheet_pdf[0].rect,f'Schematic size on p.{num}')
        drawing.insert_text((36,18),f'{num:02d} / {total}     /     {revision}    /    {tag}',
                            fontsize=9,fontname='hebo',color=(0,.35,.38))
check(len(doc)==total==20,'Expected a single 20-page manual')
doc.set_toc([[1,name,i] for i,name in enumerate(titles,1)])
for rect,n in links:
    doc[0].insert_link({'kind':pdf.LINK_GOTO,'from':rect,'page':n-1,'to':pdf.Point(0,0)})
doc.set_metadata({'title':title,'subject':'工程验证版，禁止直接投板','author':'S31 hardware project'})
if preview:
    for p in doc:
        p.insert_text((15,337),'A2 PREVIEW   /   INCOMPLETE PCB   /   DO NOT BUILD',fontsize=9,
                      fontname='hebo',color=(.82,.24,.05),rotate=90)
    doc.set_metadata({'title':title+' - 临时板排版预览','subject':'布线未完成，禁止使用'})
doc.save(out,garbage=4,deflate=True)
doc.close()
with pdf.open(out) as result:
    check([e[2] for e in result.get_toc()]==list(range(1,21)),'PDF bookmarks')
    check([l['page']+1 for l in result[0].get_links()]==[n for _,n in links],'PDF contents')
    print(out,len(result),'pages,',len(rows),'pins,',len(links),'links')
