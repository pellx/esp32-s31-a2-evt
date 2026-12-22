"""Rebuild the Chinese review manual from KiCad outputs and the current pin table.
Usage: python manual.py <directory with front.png back.png sch.pdf hx28005.pdf Ptop.pdf Pbottom.pdf> <output PDF>
Python 3.11, reportlab, pymupdf. Fonts come from Windows. See README.
"""
import sys, os, csv, io, re
from pathlib import Path
from reportlab.pdfgen.canvas import Canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.colors import HexColor
import pymupdf as pdf

D=Path(sys.argv[1])
out=Path(sys.argv[2])
project=Path(__file__).resolve().parent
rows=list(csv.reader((project/'pins.csv').open(encoding='utf-8-sig')))[1:]
assert len(rows)==128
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
c.setTitle('ESP32-S31 电路板用户手册 · A0-WIP')
titles=['封面与目录','板面与接口定位','供电与串口下载','USB 主机与麦克风','存储与扬声器','扩展、显示与无线','正面铜层与丝印','背面铜层与丝印','完整原理图','主控引脚 01–21','主控引脚 22–41','主控引脚 42–61','接口 J1–J5','排针 J6–J8','验收记录与故障排查']
titles += ['鸿讯 28005 模块接线','28005 电容款接口参考原理图']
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
    for ch in msg:
        if ch=='\n' or (pdfmetrics.stringWidth(s+ch,font,sz)>w and ch not in '，。；、）！'):
            text(x,y,s.rstrip(),sz,col,font);y+=lead;s=''
            if ch=='\n':continue
        s+=ch
    if s:text(x,y,s,sz,col,font)
    return y
def page(i,label,tag,desc):
    box(0,0,W,6,teal)
    text(38,34,'ESP32-S31     /     '+tag,9,teal,'eb')
    text(557,34,'A0-WIP     /     2026.12.22',9,muted,'eb',True)
    text(38,81,label,26,navy,'bd')
    text(39,108,desc,10.7,muted)
    box(38,124,519,1,line)
    box(38,796,519,.7,line)
    text(38,818,'工程审查版    /    28005 模块外接，裸屏插座未装，未经实物验证',9,rust,'bd')
    text(557,818,'S31     •     %02d  /  17'%i,9,muted,'eb',True)
def sub(y,v):
    box(38,y-12,4,15,teal);text(50,y,v,14,navy,'bd')
def note(y,title,msg,h=77):
    box(38,y,519,h,warm)
    text(51,y+21,title,11.5,rust,'bd')
    end=flow(51,y+41,msg,483,10.4,15,rust)
    assert end<y+h-3,(end,title)
def table(y,heads,values,widths,ht=26,sz=10):
    assert sum(widths)==519
    for n,row in enumerate([heads]+values):
        top=y+ht*n
        box(38,top,519,ht,navy if not n else (pale if n%2 else '#FAFCFC'))
        x=38
        for j,(v,w) in enumerate(zip(row,widths)):
            a=sz if n else max(9,sz-.2)
            font='bd' if not n or j==0 else 'cn'
            while pdfmetrics.stringWidth(str(v),font,a)>w-10:a-=.2
            assert a>=6.3,(row,v,a,w)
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
for i,(a,b) in enumerate([('A0-WIP','工程审查版'),('64 × 65 mm','双层板  /  板厚 1.6 mm'),('38 GPIO','三个 2.54 mm 排针')]):
    y=277+i*67
    text(39,y,a,17,white,'eb')
    text(39,y+20,b,10,'#BFDBDF')
text(39,493,'2026.12.22     /     KiCad 10.0.9     /     01 of 17',10,'#C0D6DB','eb')
text(38,556,'使用与查图',16,navy,'bd')
toc=[(2,'板面与接口定位'),(3,'供电与串口下载'),(4,'USB 主机与麦克风'),(5,'存储与扬声器'),(6,'扩展、显示与无线'),(7,'正反面 PCB 图'),(9,'完整原理图'),(10,'主控 61 脚对照'),(13,'接口与排针表'),(15,'验收与故障排查')]
toc += [(16,'鸿讯 28005 模块接线'),(17,'显示与触摸参考图')]
for j,(n,v) in enumerate(toc):
    x=39+263*(j//6); y=581+20*(j%6)
    text(x,y,'%02d'%n,10,teal,'eb');text(x+33,y,v,11,ink,'bd')
note(705,'仅供审查，暂不投板','外接鸿讯 28005 电容款时按第 16 页逐线连接，禁止同序直插。主板没有裸屏插座。功放底盘接法、USB 信号质量及整板实测仍待确认。图中五个器件使用简化机械模型。',88)
end()

page(2,'板面与接口定位','BOARD MAP','正面观察时，天线朝上、USB-A 在左、TF 卡口在下。背面图按左右翻转显示。')
for x,name,caption in [(30,'front','正面   /   元件与接口'),(300,'back','背面   /   保护与去耦')]:
    box(x+6,143,253,271,'#EFF4F3')
    pic(name,x+6,143,253,271)
    text(x+17,433,caption,11,teal,'bd')
table(453,['位号','位置与用途','连接要点'],[
['J1','右上，UART0 下载','从左到右为 TX、RX、GND，接 3.3 V 逻辑'],
['J2','左下，稳压 5 V 输入','左正右地，核对锁扣与线束极性'],
['J3','左侧，USB-A 主机','供外设使用，禁止由此反向供电'],
['J4','下边，microSD','卡尾预计伸出约 2.5 mm，11 mm 范围仅为卡片活动区'],
['J5','左侧，两针 PH','下正上负，8 Ω 桥接负载，两端均不得接地'],
['J6–J8','中部至右侧，GPIO','各排上端方焊盘为 1 脚，末脚为地'],
['SW1 / SW2','左上复位，右上启动','RESET 拉低 EN，BOOT 拉低 GPIO61']], [79,176,264],27,10.1)
flow(39,701,'板上四个 2.70 mm 非金属化孔用于 M2.5 安装。必须在两面使用外径不超过 5.5 mm 的绝缘紧固件，装壳前复核 H4 与 J6 插壳的余量。USB-A 开口或金属实体相对左板边约伸出 3.24 mm，KiCad 封装包络约伸出 3.78 mm，外壳和插头包胶按包络另留空间。',510)
flow(39,766,'图示为 KiCad 渲染。J2、J4、L1、U1、U4 使用简化包络，尺寸以机械图和实物为准。',510,9.8,15,muted)
end()

page(3,'供电与串口下载','POWER   /   UART0','所有数值均为设计预算或建议试验条件。未验证温升、峰值电流及负载阶跃。')
sub(154,'从 J2 输入稳压 5 V')
flow(39,181,'J2 为 JST B2P-VH，1 脚接 +5 V，2 脚接 GND。使用能限流的稳压电源，建议电源容量至少 2.5 A。先断电核对线束和极性，确认 5 V、3.3 V 对地无短路。',508)
table(227,['负载','电压','设计预留','说明'],[
['主控模组','3.3 V','600 mA','包含无线活动的设计余量，待测峰值'],
['TF / 功放','3.3 V','300 / 450 mA','分别计入同时读写和放音'],
['显示及触摸','3.3 V','200 mA','暂估占位，不能据此选择背光驱动'],
['USB 外设','5 V','500 mA','受开关、供电和实际压降约束']], [100,68,104,247],27)
flow(39,388,'3.3 V 预算合计 1.55 A。若降压效率取 85%，再加 0.50 A 外设负载，5 V 输入约 1.70 A。AP63203 经 3.9 µH 电感供电，核对 C7、C8 的实际有效容量。首次通电先不接外设，确认 3.3 V 正常、J3 默认不输出，异常发热或电流突增立即断电。',510)
sub(464,'J1 接外置 USB-UART')
table(482,['板端','信号','适配器端'],[['1','UART0 TX / GPIO58','接适配器 RX'],['2','UART0 RX / GPIO59','接适配器 TX'],['3','GND','接适配器 GND，保持共地']], [70,218,231],26)
block(616,'进入下载模式','按住 BOOT，按下 RESET 至少 1 ms 后松开。保持 BOOT 约 0.1 s 再松开。选择支持 ESP32-S31 的工具与对应串口下载，结束后松开 BOOT 并再次复位。核对 GPIO60 为高，避免外部电路改变 GPIO36、37、60、61 的启动电平。')
note(705,'只接串口收发和地','J1 没有供电脚。禁止使用 5 V 逻辑、RS-232 电平或适配器电源线。EN 采用 10 kΩ 与 1 µF 延时。')
end()

page(4,'USB 主机与麦克风','USB HOST','J3 只有一个外设口。USB 麦克风与其他设备在同一端口换插，均需要配套固件。')
block(157,'启用主机与电源保护','确认供电正常后再启用 GPIO4。AP2171WG-7 输出 HOST_5V，GPIO5 接低有效故障信号。出现故障时关闭 GPIO4、记录状态并排除过载，确认外设和开关已恢复后再使能。D1 负责静电防护。')
table(231,['项目','当前设计','验收边界'],[
['数据极性','J3.2 为 D-，J3.3 为 D+','分别经 R6、R7 接 U1.54、U1.55'],
['平面线长','21.557 / 22.112 mm','各换层一次，差约 0.555 mm'],
['对侧接地','串阻之后约 68% / 73%','最长缺口约 2.26 mm，需复核回流'],
['端口电流','预算上限 500 mA','不能用开关的过流门限代替额定值']], [90,183,246],29,10)
block(407,'固件要求','使用支持 esp32s31 的 ESP-IDF、USB Host Library 和适配的 UAC 与 HID 类驱动。初始化内置 OTG PHY，并持续处理主机事件。首测选 UAC 1.0 麦克风及低功耗 HID 键盘。兼容范围以具体设备、供电和描述符为准。')
block(505,'建议分三步验证','1    枚举麦克风，记录 VID/PID、等时输入端点及采样格式。录制 30 秒已知语音到 TF，播放并核对时长、帧数和声音。\n2    停止后拔插及录音中拔插各做恢复测试，目标连续 5 轮重新枚举和录音。\n3    替换为键盘，检查按下和松开报告，再换回麦克风复录。三项目前均待实测。')
note(653,'禁止主机对接和外部回供','J3 禁止接双 A 线、电脑主机或会主动回送 VBUS 的外设。关断保护有条件，不能保证使能时阻断倒灌。断电后先移除外设并确认 VBUS 已放电，再恢复 J2 输入。',91)
flow(39,773,'布线长度不含过孔孔壁和电阻本体。需按最终叠层复核 90 Ω 差分阻抗及信号质量。',511,9.6,15,muted)
end()
page(5,'存储与扬声器','SDMMC   /   I2S','J4 接 microSD，J5 接桥接扬声器。外接麦克风使用 J3，本版没有板载麦克风。')
note(144,'挂载前务必锁定 Slot 1 和单线模式','每次初始化和重试都明确指定 Slot 1、位宽 1、3.3 V。GPIO38 始终配置为输入。若启用四线，驱动可能将 D3 拉高，插卡后检测开关却会将 GPIO38 接地。',87)
sub(267,'J4 从下方插入')
table(285,['信号','连接','用途'],[
['D0 / CMD','GPIO35 / GPIO40','数据和命令，10 kΩ 上拉'],
['CLK','GPIO39 经 R8 串联 22 Ω','低速初始化，再逐步验证读写'],
['CD','GPIO38，R14 上拉','空座高，插卡低，软件消抖'],
['DAT1–3','仅上拉','禁用四线和 1.8 V 切换']], [100,185,234],27)
flow(39,445,'断电按卡座键位插卡，不能强推。首测使用已备份的卡，关闭挂载失败自动格式化。先验证写入、关闭、卸载和重读，文件一致后再录音。写入时勿拔卡或断电。拔卡前停止录放，排空缓冲并卸载。',509)
block(520,'J5 连接一只 8 Ω 无源扬声器','J5.1 为 VoP，J5.2 为 VoN。两端均为开关输出，不得接地、共用负端或接普通示波器地夹。NS4168 使用 3.3 V，实际功率待测。C15 暂缓采购，须核对替代料与焊盘。装配前须确认 U4 的裸露底盘能否接地。')
block(620,'I²S 播放与联合试验','GPIO1 输出 BCLK，GPIO6 输出 LRCLK，GPIO0 输出数据。先用 48 kHz 标准 I²S，左右槽各 16 位，BCLK 为 1.536 MHz。先送零，再将 GPIO7 拉高选择右声道，小音量试播。关断先送零再将 GPIO7 拉低。\n录音和播放使用独立缓冲与不同文件，记录 USB 丢帧、播放欠载和写卡延迟，再加入 Wi-Fi 流量重测。')
end()

page(6,'扩展、显示与无线','EXPANSION   /   RADIO','从元件面看，三个排针由左到右依次为 J6、J7、J8。丝印数字表示 GPIO 编号。')
block(155,'接杜邦线前先核对列与行','各排以顶部方焊盘为 1 脚，首脚为 3.3 V 输出，末脚接地。J6 和 J7 读右侧标记，J8 读左侧标记。J8 起点比其他两排高 13 mm，须按单排计数。GPIO 禁止输入 5 V 或经排针反向供电。')
table(232,['接口','信号范围','使用提示'],[
['J6','GPIO2、3、8–11、20–25','28005 用 8–11 脚接 SPI2，详见第 16 页'],
['J7','GPIO12–19、48–51','使用复用功能前先核对固件资源'],
['J8','GPIO33、34、42–47、52–57','33、34 涉及 USB 调试，54–57 涉及 JTAG']], [61,192,266],31,10)
sub(393,'2.8 寸显示与电容触摸    /    鸿讯 28005')
flow(39,418,'模块使用 3.3 V、四线 SPI 和 FT6336U 触摸，分辨率为 240 × 320。带触摸外形为 51 × 86 × 7.9 mm。\n按实物选择 ST7789V 或 ILI9341V 初始化程序。模块独立固定，线束避开天线。',510)
note(475,'模块按第 16 页换序接线，裸屏不能接排针','第 17 页为模块内部参考图。J2 为 18 针显示，J3 为独立 6 针触摸。指定裸屏的排线触点面、间距、厚度、对应插座及背光额定参数仍待核对。主板没有裸屏驱动电路。',86)
block(601,'Wi-Fi 与天线','模组 PCB 天线向上伸出板边约 6 mm。保持天线周围远离金属外壳、电池、屏框和线束。装壳前后分别测试扫描、连接、吞吐及连续传输下的电源跌落。')
block(697,'机械约束','H1 与 H4 的头部投影下方有走线或过孔。采用绝缘螺钉和绝缘支柱，头部外径不超过 5.5 mm。先固定板，再插 J6。居中宽 3.5 mm 的插壳按螺钉头投影估算距 H4 约 0.6 mm，KiCad 封装包络名义间距约 0.28 mm，实际线束须试装。')
end()

for i,side,desc in [(7,'正面','正视元件面，USB-A 向左，排针 1 脚在上。红色表示顶层铜。'),(8,'背面','从背面观察，天线仍在上方，USB-A 在右。蓝色表示底层铜。')]:
    page(i,side+'铜层与丝印','PCB    /    '+('FRONT' if i==7 else 'BACK'),desc)
    box(38,148,519,536,'#F2F6F7')
    text(38,716,'64 × 65 mm     /     '+('F.Cu   +   F.Silkscreen' if i==7 else 'B.Cu   +   B.Silkscreen'),13,teal,'eb')
    flow(38,743,('U1 居上，J4 朝下。J2 左正右地，J5 下正上负。板框仅表示基板，接口与天线可能伸出轮廓。' if i==7 else 'D1、R6、R7 位于 USB 信号路径上。C13、C14 位于卡座背面，装配夹具及外壳须避让。')+' 图纸按页面缩放，制板以重新审批的工程数据为准。',516,10.4,17)
    end()

def grid(i,part,rs):
    page(i,part,'PINOUT    /    '+str(i-9).zfill(2),'脚号按元件定义。方向以主控或板端为准，网络名与原理图一致。NC 表示载板无外部连接。')
    data=[]
    for r in rs:
        f,no,pin,name,io,net=r[0],r[3],r[4],r[5],r[6],r[8]
        if net.startswith('unconnected'):net='NC'
        if f=='U1':dest=' / '.join(r[9].split('、')[:2]) if net not in ('GND','+3V3','NC') else {'GND':'公共地','+3V3':'稳压输出','NC':'绑带保留'}[net]
        else:dest=r[7]
        if f=='U1' and no=='41':dest='九块中心地焊盘'
        data.append([f+'.'+no,name,io,net,dest])
    y=table(146,['引脚','功能','方向','网络','对端示例' if i!=13 else '电平或用途'],data,[54,151,80,99,135],23.65 if i==13 else 25.3,9.7)
    desc={10:'GPIO36 采用模组内部上拉。不得通过外部器件改变电源电压选择绑带。',11:'GPIO37 由 R16 上拉。GPIO60 保持高电平，GPIO61 由 BOOT 控制。',12:'模组 54、55 脚为专用 USB D−、D+。请区别模组脚号与 GPIO 编号。',13:'SH 表示屏蔽壳。J4.9 插卡时接通 J4.10。J5 两端悬浮驱动，禁止接地。'}[i]
    flow(38,y+26,desc,518,10.4,16,navy,'bd')
    flow(38,y+57,'完整同网端点、串联器件和逐脚来源见随工程提供的 pins.csv。信号按 3.3 V 域使用，专用 USB 和音频输出应遵循对应接口要求。',517,9.7,15,muted)
    end()
for i,a,b in [(10,0,21),(11,21,41),(12,41,61)]:grid(i,'U1 主控引脚  /  %02d–%02d'%(a+1,b),rows[a:b])
grid(13,'J1–J5 接口逐针表',rows[61:84])
page(14,'J6–J8 扩展排针','PINOUT    /    05','从各自的 1 脚向下数。括号内为 U1 的物理脚号，空白位置表示该排没有此针。')
index={(r[0],int(r[3])):r for r in rows[84:]}
def label(f,no):
    if (f,no) not in index:return ''
    r=index[f,no]
    if r[8] in ['GND','+3V3']:return '3.3 V 输出' if no==1 else 'GND'
    return r[8].replace('/IO','GPIO')+'    ('+r[9].replace('U1.','')+')'
table(143,['排针脚号','J6    /    SPI2、GPIO','J7    /    GPIO','J8    /    GPIO'],[[i]+[label(f,i) for f in ['J6','J7','J8']] for i in range(1,17)],[78,147,147,147],27.4,10.6)
block(649,'可用信号与复用限制','J6 的 8–13 脚依次为 GPIO20–25，可选 SPI2 时钟、D、Q、片选、HOLD、WP。J8 的 GPIO33、34 切换为普通 GPIO 前，先确认 USB Serial/JTAG 状态。启用引脚 JTAG 时预留 GPIO54–57。')
text(39,762,'上电前确认外设没有驱动冲突。板上没有 5 V 电平转换。',10.5,rust,'bd')
end()
page(15,'验收记录与故障排查','VERIFICATION','A0-WIP   /   KiCad 10.0.9   /   工程内含原生报告和逐项测试步骤。')
table(146,['检查对象','结果','证据与边界'],[
['原理图 ERC','0 错误 / 0 警告','48 件，70 个有效网络，222 个已接端点'],
['PCB DRC','0 错误 / 0 警告','0 未连接，0 图板差异，已重铺地铜'],
['引脚与装配','静态核对','128 行逐针表，5 个简化模型，须试装'],
['显示与触摸','线表已核对','28005 外接待测，裸屏插座和背光待核'],
['电源与 Wi-Fi','待实测','检查峰值、射频、热稳态和掉电恢复'],
['USB 主机','待实测','含供电、保护、麦克风、重插及 HID 换插'],
['音频与 TF','待确认 / 待测','功放底盘、8 Ω 放音、读写及联合负载']], [116,120,283],29,10.1)
sub(417,'常见问题与检查顺序')
for i,(a,b) in enumerate([('无法下载','确认 J2 电压和共地，核对板端 TX 与适配器 RX。重试 BOOT 时序。'),('USB 无响应','查 GPIO4、GPIO5 和 VBUS，再看设备描述符与驱动事件。禁止外接电源回灌。'),('卡无法挂载','先断电查插卡方向。确认 GPIO38 为输入、Slot 1、单线模式及 3.3 V。'),('扬声器无声','核对 GPIO7 和右声道数据。断电检查两根扬声器线，禁止接地试音。')]):
    y=444+i*41
    text(40,y,a,10.7,teal,'bd')
    flow(149,y,b,400,10.5,16)
note(614,'检查范围','主板与模块参考图分别做 ERC。主板 DRC 不覆盖外部跳线。模块图按鸿讯 28005 V1.1 第 3、4 页核对，未提供可生产的转接板。固件、接线和实物均待测试。',83)
flow(39,726,'资料索引    乐鑫模组规格书 v0.5、Molex SD-104031-001 Rev B2、NS4168 V1.2 / V1.3、AP2171 DS31564。详见 pins.csv、bom.csv 及 validation 目录内的原始资料链接。',508,9.6,16,muted)
end()
page(16,'鸿讯 28005 电容模块接线','DISPLAY    /    HARNESS','从模块 J1 的方焊盘 VCC 开始数。主板接 J6，主板 J1 是串口。下表的方向相对主板。')
with (project/'validation/hx28005/j1-j6.csv').open(encoding='utf-8-sig',newline='') as f:
    harness=list(csv.reader(f))[1:]
assert len(harness)==14
wiring=[]
for jack,name,pin,net,mode,tip in harness:
    if pin!='-': assert index['J6',int(pin)][8]==net
    wiring.append([jack,name,pin,net.replace('/IO','GPIO'),mode,tip])
table(141,['模块 J1','信号','主板 J6','主板网络','方向','接线说明'],wiring,[56,72,57,80,79,175],24,10.2)
note(516,'共 13 根线，禁止两排针同序直插','先断电。模块 J1.2 是地，接主板 J6.14。模块 J1.13 与主板 J6.3 均悬空。模块用 3.3 V，禁止接 5 V。模块的独立 SD 排针留空，存储使用主板 J4。',78)
sub(627,'首次联调')
flow(39,652,'逐线查短路与极性。先限流，片选置高，背光置低。触摸走 I²C，SCL 和 SDA 各有 10 kΩ 上拉，先核对实装。分别复位显示和触摸，再检查纯色画面、触摸中断和四角坐标。',510)
flow(39,706,'GPIO2 只驱动模块的 LED 控制端。全亮刷屏时合并测试 Wi-Fi、USB 录音与写卡，记录 3.3 V 跌落和峰值。200 mA 是设计预留，模块手册未给出最大电流。',510)
text(39,773,'依据    鸿讯电子 28005 V1.1  第 1–5 页    /    仅适用带转接板的 FT6336U 电容款',9.6,teal,'bd')
end()
c.save()
doc=pdf.open(stream=mem.getvalue(),filetype='pdf')
for i,(fname,rect) in enumerate([('Ptop.pdf',(281,281,467,470)),('Pbottom.pdf',(375,281,561,470))]):
    board=pdf.open(D/fname)
    doc[6+i].show_pdf_page(pdf.Rect(44,154,551,678),board,0,clip=pdf.Rect(rect))
sch=pdf.open(D/'sch.pdf')
assert len(sch)==1
doc.insert_pdf(sch,start_at=8)
doc[8].insert_text((36,20),'09 / 17     /     ESP32-S31    /    A0-WIP    /    SCHEMATIC',fontsize=9,fontname='hebo',color=(0,.35,.38))
hx=pdf.open(D/'hx28005.pdf')
assert len(hx)==1
doc.insert_pdf(hx)
doc[16].insert_text((36,18),'17 / 17     /     HONGXUN 28005    /    CAPACITIVE OPTION    /    REFERENCE ONLY',fontsize=9,fontname='hebo',color=(0,.35,.38))
doc.set_toc([[1,name,i] for i,name in enumerate(titles,1)])
for j,(n,v) in enumerate(toc):
    x=39+263*(j//6); y=581+20*(j%6)
    doc[0].insert_link({'kind':pdf.LINK_GOTO,'from':pdf.Rect(x,y-15,x+225,y+4),'page':n-1,'to':pdf.Point(0,0)})
assert len(doc)==len(titles)==17
doc.set_metadata({'title':'ESP32-S31 电路板用户手册 · A0-WIP','subject':'工程审查版，禁止直接投板','author':'S31 hardware project'})
doc.save(out,garbage=4,deflate=True)
print(out,len(doc))
