"""Lightweight animated welcome screen; the AI loads only after Start."""
import tkinter as tk
import math,time,random
from .backend import ROOT,DATA
from .artwork import render_sprites

BG,PANEL,CYAN,PINK,YELLOW,MUTED='#0b0b0f','#0b0b0f','#f2ede4','#ff2a3c','#ff2a3c','#8b8792'
MONO='Bahnschrift'

def welcome():
    root=tk.Tk();root.title('Saber Companion');root.resizable(False,False)
    root.geometry(f'960x540+{max(0,(root.winfo_screenwidth()-960)//2)}+{max(0,(root.winfo_screenheight()-540)//2)}')
    icon=ROOT/'animations/saber.ico'
    if icon.exists():root.iconbitmap(str(icon))
    canvas=tk.Canvas(root,width=960,height=540,bg=BG,highlightthickness=0);canvas.pack()
    try:
        path=render_sprites(ROOT/'animations/startup.jpg',(960,540),DATA/'render-cache/startup',grid=1)[0]
        photo=tk.PhotoImage(file=str(path));canvas.create_image(0,0,image=photo,anchor='nw')
    except Exception:
        photo=None
    canvas.create_rectangle(0,0,960,540,fill=BG,stipple='gray50',outline='')

    # neon title bar (window chrome)
    root.overrideredirect(True)
    canvas.create_rectangle(0,0,960,30,fill='#f2ede4',outline='')
    canvas.create_line(0,30,960,30,fill=CYAN)
    canvas.create_text(14,15,text='◢',fill=PINK,font=('Segoe UI Symbol',11),anchor='w')
    canvas.create_text(34,15,text='SABER://BOOT',fill=CYAN,font=(MONO,10,'bold'),anchor='w',tags='bar')
    canvas.create_text(150,15,text='│  SECURE LINK  │  NODE 01',fill='#77737e',font=(MONO,9),anchor='w',tags='bar')
    close_bg=canvas.create_rectangle(916,0,960,30,fill='#f2ede4',outline='',tags='close')
    close_x=canvas.create_text(938,15,text='✕',fill='#07070a',font=(MONO,11,'bold'),tags='close')
    canvas.tag_bind('close','<ButtonRelease-1>',lambda e:root.destroy())
    canvas.tag_bind('close','<Enter>',lambda e:(canvas.itemconfigure(close_bg,fill=PINK),canvas.itemconfigure(close_x,fill='#f2ede4')))
    canvas.tag_bind('close','<Leave>',lambda e:(canvas.itemconfigure(close_bg,fill='#f2ede4'),canvas.itemconfigure(close_x,fill='#07070a')))
    drag={}
    def start_drag(e):drag.update(x=e.x_root-root.winfo_x(),y=e.y_root-root.winfo_y())
    def do_drag(e):root.geometry(f"+{e.x_root-drag['x']}+{e.y_root-drag['y']}")
    # drag the window from anywhere on it (the START button and close box keep their own clicks)
    canvas.bind('<Button-1>',start_drag);canvas.bind('<B1-Motion>',do_drag)
    # keep a taskbar button even without the Windows title bar, so it can't get lost behind other windows
    def show_in_taskbar():
        try:
            from .shell_identity import taskbar_window
            taskbar_window(root)
            root.withdraw();root.deiconify();root.lift();root.focus_force()
        except Exception:
            pass
    root.after(60,show_in_taskbar)

    # outer neon frame with cut corners, pink brackets and hatch
    def cut_frame(x1,y1,x2,y2,cut,**kw):
        return canvas.create_polygon(x1+cut,y1,x2,y1,x2,y2-cut,x2-cut,y2,x1,y2,x1,y1+cut,**kw)
    cut_frame(24,46,936,516,18,fill='',outline=CYAN,width=1)
    for (x,y,dx,dy) in ((24,46,1,1),(936,46,-1,1),(24,516,1,-1),(936,516,-1,-1)):
        canvas.create_line(x,y+dy*28,x,y,x+dx*28,y,fill=PINK,width=3)
    for i in range(6):canvas.create_line(860+i*10,58,866+i*10,68,fill=PINK,width=2)
    canvas.create_text(40,62,text='// AVALON LINK',fill=CYAN,font=(MONO,8),anchor='w')

    # main panel
    cut_frame(48,300,912,492,16,fill=PANEL,outline=CYAN,width=1)
    canvas.create_rectangle(48,316,52,476,fill=PINK,outline='')
    canvas.create_line(70,300,250,300,fill=PINK,width=3)
    canvas.create_line(256,300,290,300,fill=YELLOW,width=3)
    ex,ey=880,330
    canvas.create_polygon(ex-16,ey-18,ex+16,ey-18,ex+16,ey+2,ex,ey+20,ex-16,ey+2,fill='#1f1f29',outline=YELLOW,width=2)
    canvas.create_line(ex,ey-14,ex,ey+13,fill=CYAN,width=2);canvas.create_line(ex-7,ey-6,ex+7,ey-6,fill=CYAN,width=2)
    canvas.create_polygon(ex-9,ey-24,ex-5,ey-30,ex,ey-25,ex+5,ey-30,ex+9,ey-24,fill=YELLOW,outline='')
    canvas.create_text(70,326,text='S A B E R   /   C O N T R A C T   0 1',anchor='nw',fill=YELLOW,font=('Bahnschrift SemiBold',12))
    headline='Your companion awaits.'
    head=canvas.create_text(69,357,text='',anchor='nw',fill='#f2ede4',font=('Bahnschrift',29,'bold'))
    caret=canvas.create_rectangle(0,0,0,0,fill=PINK,outline='')
    underline=canvas.create_line(70,402,70,402,fill=CYAN,width=2)
    subtitle=canvas.create_text(71,414,text='> blade drawn. link secured. at your side.',anchor='nw',fill=PANEL,font=(MONO,10))
    status=canvas.create_text(72,466,text='SYS://LOCAL_LINK  ::  READY',anchor='w',fill=MUTED,font=(MONO,9))
    # boot bar
    segments=[canvas.create_rectangle(72+i*14,440,82+i*14,446,fill='#262631',outline='') for i in range(18)]

    accepted=[False]
    def start():accepted[0]=True;root.destroy()
    button=tk.Button(root,text='▶  START  /  CONNECT',command=start,bg=YELLOW,fg=BG,activebackground=PINK,activeforeground=BG,
                     font=('Bahnschrift',13,'bold'),bd=0,relief='flat',padx=20,pady=14,cursor='hand2',
                     highlightthickness=0)
    button.bind('<Enter>',lambda e:button.configure(bg=PINK))
    button.bind('<Leave>',lambda e:button.configure(bg=YELLOW))
    glow=canvas.create_rectangle(645,418,895,476,outline=YELLOW,width=2)
    item=canvas.create_window(770,447,window=button,width=245,height=52)
    canvas.create_line(648,478,892,478,fill=CYAN)
    canvas.create_text(892,488,text='ENTER ↵',fill='#8b8792',font=(MONO,8),anchor='e')

    sparks=[canvas.create_rectangle(0,0,2,2,fill=random.choice((CYAN,PINK,YELLOW)),outline='') for _ in range(16)]
    begun=time.monotonic()
    def mix(c1,c2,f):
        f=max(0.0,min(1.0,f))
        a=[int(c1[i:i+2],16) for i in (1,3,5)];b=[int(c2[i:i+2],16) for i in (1,3,5)]
        return '#%02x%02x%02x'%tuple(int(x+(y-x)*f) for x,y in zip(a,b))
    def animate():
        try:
            t=time.monotonic()-begun
            # gentle rising sparkles
            for n,spark in enumerate(sparks):
                x=60+(n*61)%840+math.sin(t*0.6+n)*6
                y=290-((t*(10+n%5*3)+n*37)%240)
                canvas.coords(spark,x,y,x+2,y+2)
            # typewriter headline with blinking caret
            shown=min(len(headline),int(max(0,t-0.3)*18))
            canvas.itemconfigure(head,text=headline[:shown])
            x2,_,_,_=canvas.bbox(head) or (69,0,69,0)
            right=(canvas.bbox(head) or (69,357,69,357))[2]
            typing=shown<len(headline)
            visible=typing or int(t*2)%2==0
            canvas.coords(caret,right+4,364,right+16,398)
            canvas.itemconfigure(caret,state='normal' if visible else 'hidden')
            # underline sweeps under the headline once typed
            done_at=0.3+len(headline)/18
            sweep=max(0.0,min(1.0,(t-done_at)/0.6))
            canvas.coords(underline,70,402,70+(right-70)*sweep,402)
            # subtitle fades in
            canvas.itemconfigure(subtitle,fill=mix(PANEL,CYAN,(t-done_at-0.2)/0.8))
            # loading bar fills once, then READY
            filled=min(len(segments),int(max(0,t-0.2)*7))
            for i,seg in enumerate(segments):
                canvas.itemconfigure(seg,fill=CYAN if i<filled else '#262631')
            ready=filled>=len(segments)
            canvas.itemconfigure(status,text='SYS://ROUND_TABLE  ::  '+('READY' if ready else 'LINKING'+'.'*(int(t*3)%4)),
                                 fill=YELLOW if ready else MUTED)
            # breathing glow around START
            breath=(math.sin(t*2.2)+1)/2
            canvas.itemconfigure(glow,outline=mix('#1f1f29',YELLOW,breath) if ready else '#1f1f29')
            root.after(40,animate)
        except tk.TclError:
            pass
    root.bind('<Return>',lambda event:start());root.bind('<Escape>',lambda event:root.destroy())
    root.after(200,root.focus_force)
    animate();root.mainloop()
    return accepted[0]
