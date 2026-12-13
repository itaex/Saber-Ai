"""A lightweight chibi companion using the same chat/speech engine as the main UI."""
from .user import USER_NAME, USER_AR, DISCORD_NAME
import math
import time
import tkinter as tk
from .backend import ROOT, DATA
from .artwork import render_sprites

INK='#0b0b0f'
GOLD='#ff2a3c'
MUTED='#8b8792'
WHITE='#f2ede4'
CYAN='#f2ede4'
PINK='#ff2a3c'
CLEAR='#010203'


def keep_visible(window):
    """Keep a restored companion inside the nearest monitor's work area."""
    import ctypes as C
    from ctypes import wintypes as W
    class MonitorInfo(C.Structure):
        _fields_=[('size',W.DWORD),('monitor',W.RECT),('work',W.RECT),('flags',W.DWORD)]
    u=C.windll.user32
    u.GetAncestor.argtypes,u.GetAncestor.restype=[W.HWND,W.UINT],W.HWND
    u.MonitorFromWindow.argtypes,u.MonitorFromWindow.restype=[W.HWND,W.DWORD],W.HANDLE
    u.GetMonitorInfoW.argtypes=[W.HANDLE,C.POINTER(MonitorInfo)]
    window.update_idletasks()
    info=MonitorInfo(size=C.sizeof(MonitorInfo))
    if not u.GetMonitorInfoW(u.MonitorFromWindow(u.GetAncestor(window.winfo_id(),2),2),C.byref(info)):return
    r=info.work
    w=min(window.winfo_width(),r.right-r.left);h=min(window.winfo_height(),r.bottom-r.top)
    x=max(r.left,min(window.winfo_x(),r.right-w));y=max(r.top,min(window.winfo_y(),r.bottom-h))
    window.geometry(f'{w}x{h}{x:+d}{y:+d}')


def cut_panel(canvas,x,y,w,h,fill=INK,outline=GOLD,width=1,tags=()):
    cut=14
    return canvas.create_polygon(x+cut,y,x+w-28,y,x+w-18,y+8,x+w,y+8,
        x+w,y+h-cut,x+w-cut,y+h,x+28,y+h,x+18,y+h-8,x,y+h-8,x,y+cut,
        fill=fill,outline=outline,width=width,tags=tags)


class MiniCompanion:
    def __init__(self,app):
        self.app=app
        self.window=tk.Toplevel(app.root)
        self.window.title('Saber Companion · Mini')
        self.window.overrideredirect(True)
        self.window.attributes('-transparentcolor',CLEAR)
        self.window.attributes('-topmost',app.settings['always_on_top'])
        self.window.geometry('340x540+80+140')
        self.window.withdraw()
        self.visible=False
        self.dragged=False
        self.last_text=None
        self.last_state=None
        self.react_until=0
        self.started=time.monotonic()
        c=self.canvas=tk.Canvas(self.window,width=340,height=540,bg=CLEAR,highlightthickness=0)
        c.pack(fill='both',expand=True)
        # one clean panel with a soft outer glow line
        cut_panel(c,6,10,328,140,fill=INK,outline='#1f1f29',width=1)
        cut_panel(c,9,13,322,134,fill=INK,outline='#262631',width=1)
        # corner brackets: gold top-left / bottom-right, blue top-right / bottom-left
        c.create_line(9,40,9,13,40,13,fill=GOLD,width=2)
        c.create_line(331,118,331,147,300,147,fill=GOLD,width=2)
        c.create_line(292,13,331,13,331,30,fill=CYAN,width=2)
        c.create_line(9,128,9,147,44,147,fill=CYAN,width=2)
        # crimson blade stripe on the left edge
        c.create_rectangle(9,52,12,108,fill=PINK,outline='')
        c.create_polygon(9,108,12,108,12,114,fill=PINK,outline='')
        # header
        c.create_text(28,33,text='S A B E R',fill=GOLD,font=('Bahnschrift',12,'bold'),anchor='w')
        c.create_text(120,34,text='\u2694 LINK',fill='#8b8792',font=('Consolas',8,'bold'),anchor='w')
        c.create_oval(258,30,264,36,fill=CYAN,outline='')
        self.state=c.create_text(312,33,text='ONLINE',fill=CYAN,font=('Consolas',8,'bold'),anchor='e')
        c.create_line(27,49,96,49,fill=GOLD,width=2)
        c.create_line(100,49,312,49,fill='#f2ede4')
        c.create_line(27,51,110,51,fill=PINK,width=2)
        self.reply=tk.Text(self.window,height=3,bg=INK,fg=WHITE,font=('Segoe UI',10),
            wrap='word',relief='flat',bd=0,highlightthickness=0,cursor='arrow',padx=2,pady=2)
        self.reply.insert('1.0',f"I'm here, {USER_NAME}.")
        self.reply.configure(state='disabled')
        c.create_window(26,58,window=self.reply,width=288,height=66,anchor='nw')
        c.create_polygon(146,148,170,166,184,148,fill=INK,outline=CYAN)
        cut_panel(c,18,173,304,42,outline=CYAN)
        c.create_text(32,165,text='> TYPE A MESSAGE_',anchor='w',fill=PINK,font=('Consolas',7,'bold'))
        self.entry=tk.Entry(self.window,bg=INK,fg=WHITE,insertbackground=PINK,font=('Consolas',10),
            relief='flat',bd=0,disabledbackground=INK,disabledforeground=MUTED)
        c.create_window(31,194,window=self.entry,width=237,height=26,anchor='w')
        self.entry.bind('<Return>',lambda e:self.send())
        def grab_keyboard(_event):
            from .ui import take_keyboard
            take_keyboard(self.entry)
        self.entry.bind('<Button-1>',grab_keyboard,add='+')
        c.create_text(293,194,text='↗',fill=CYAN,font=('Segoe UI',19),tags='send')
        c.tag_bind('send','<Button-1>',lambda e:self.send())
        paths=render_sprites(ROOT/'animations/saber-mini.png',(280,280),DATA/'render-cache/mini',grid=1)
        self.photo=tk.PhotoImage(file=str(paths[0]))
        self.halo=c.create_oval(113,462,227,475,fill='#1f1f29',outline=CYAN)
        self.character=c.create_image(170,342,image=self.photo,tags='character')
        self.thought_dots=[c.create_oval(0,0,1,1,fill=GOLD,outline='',state='hidden') for _ in range(3)]
        self.sparks=[c.create_text(0,0,text='✦',fill=(CYAN,PINK,GOLD,CYAN)[i],font=('Segoe UI',10),state='hidden') for i in range(4)]
        c.create_text(45,254,text='01 /',fill=PINK,font=('Consolas',9,'bold'))
        c.create_line(41,269,41,306,fill=PINK)
        c.create_text(286,417,text='LINK\nLIVE',fill=CYAN,font=('Consolas',8),justify='left')
        c.create_line(296,438,296,454,fill=CYAN)
        # The mic is vector artwork, so glow and scan effects remain crisp at any DPI.
        self.mic_glow=c.create_rectangle(140,478,200,532,outline='#1f1f29',width=4,tags='mic')
        cut_panel(c,143,481,54,48,outline=CYAN,tags='mic')
        c.create_oval(163,489,177,508,fill=GOLD,outline='',tags='mic')
        c.create_arc(158,494,182,515,start=180,extent=180,style='arc',outline=GOLD,width=2,tags='mic')
        c.create_line(170,515,170,521,160,521,180,521,fill=GOLD,width=2,tags='mic')
        self.scan=c.create_line(143,489,197,489,fill=PINK,width=1,tags='mic')
        self.mute_box=cut_panel(c,44,490,74,34,fill=INK,outline=CYAN,tags='mute')
        self.audio_label=c.create_text(81,507,text='MUTED',fill=CYAN,font=('Consolas',8,'bold'),tags='mute')
        self.mic_slash=c.create_line(155,519,185,489,fill=PINK,width=2,tags='mic')
        # COMMENT button drawn on the canvas: angular gold frame, crimson notch, icon + label
        x,y,w,h=18,334,108,46
        self.comment_box=c.create_polygon(x+10,y,x+w,y,x+w,y+h-10,x+w-10,y+h,x,y+h,x,y+10,
                                          fill=INK,outline=GOLD,width=2,tags='comment')
        c.create_polygon(x+w-16,y,x+w,y,x+w,y+16,fill=PINK,outline='',tags='comment')
        c.create_line(x+6,y+h-6,x+20,y+h-6,fill=CYAN,width=2,tags='comment')
        self.comment_icon=c.create_text(x+20,y+h/2,text='\u2709',fill=GOLD,font=('Segoe UI Symbol',15),tags='comment')
        self.comment_label=c.create_text(x+38,y+17,text='COMMENT',anchor='w',fill=GOLD,font=('Bahnschrift',10,'bold'),tags='comment')
        self.comment_sub=c.create_text(x+38,y+32,text='NOW \u203A',anchor='w',fill='#8b8792',font=('Consolas',8,'bold'),tags='comment')
        def comment_hover(on):
            c.itemconfigure(self.comment_box,fill=GOLD if on else INK)
            for item in (self.comment_icon,self.comment_label):c.itemconfigure(item,fill=INK if on else GOLD)
            c.itemconfigure(self.comment_sub,fill=INK if on else '#8b8792')
            c.configure(cursor='hand2' if on else '')
        def comment_click(_e):
            c.itemconfigure(self.comment_box,fill='#ff2a3c')
            self.window.after(110,lambda:comment_hover(True))
            self.app.comment_now()
            return 'break'
        c.tag_bind('comment','<Enter>',lambda e:comment_hover(True))
        c.tag_bind('comment','<Leave>',lambda e:comment_hover(False))
        c.tag_bind('comment','<ButtonRelease-1>',comment_click)
        attach=tk.Button(self.window,text='IMAGE +',command=app.attach_picture,bg=INK,fg=CYAN,activebackground=CYAN,activeforeground=INK,bd=0,relief='flat',highlightthickness=1,highlightbackground=CYAN,font=('Consolas',9,'bold'),cursor='hand2')
        c.create_window(258,345,window=attach,width=72,height=32,anchor='nw')
        self.scan_button=tk.Button(self.window,text='\u25CE SCAN',command=lambda:app.toggle_scanner(),bg=INK,fg=PINK,
            activebackground=PINK,activeforeground=INK,bd=0,relief='flat',highlightthickness=1,highlightbackground=PINK,
            font=('Consolas',9,'bold'),cursor='hand2')
        c.create_window(258,303,window=self.scan_button,width=72,height=32,anchor='nw')
        c.tag_bind('mute','<Button-1>',lambda e:self.app.mute_audio())
        # switch to the walking desktop pet (live, no restart)
        x,y,w,h=18,392,108,32
        self.pet_box=c.create_polygon(x+8,y,x+w,y,x+w,y+h-8,x+w-8,y+h,x,y+h,x,y+8,fill=INK,outline=CYAN,width=1,tags='petswitch')
        self.pet_label=c.create_text(x+w/2,y+h/2,text='\u25C6 DESKTOP PET',fill=CYAN,font=('Consolas',8,'bold'),tags='petswitch')
        def pet_hover(on):
            c.itemconfigure(self.pet_box,fill=CYAN if on else INK)
            c.itemconfigure(self.pet_label,fill=INK if on else CYAN)
            c.configure(cursor='hand2' if on else '')
        c.tag_bind('petswitch','<Enter>',lambda e:pet_hover(True))
        c.tag_bind('petswitch','<Leave>',lambda e:pet_hover(False))
        c.tag_bind('petswitch','<ButtonRelease-1>',lambda e:(self.app.switch_mini_style('pet'),'break')[1])
        # sound bars behind her (vibe mode): drawn on this canvas, under everything else
        self.bars=None
        if getattr(app,'vibe',None) is None:
            try:
                from .vibe import Vibe
                app.vibe=Vibe(app)
            except Exception as error:
                app.vibe=None
                print('vibe mode unavailable:',error)
        self.window.after(200,self.bars_tick)
        self.stop_box=cut_panel(c,222,490,74,34,fill=INK,outline='#55525c',width=2,tags='stop')
        self.stop_label=c.create_text(259,507,text='\u25A0 STOP',fill='#55525c',font=('Consolas',9,'bold'),tags='stop')
        self.stop_hover=False
        c.tag_bind('stop','<Enter>',lambda e:setattr(self,'stop_hover',True),add='+')
        c.tag_bind('stop','<Leave>',lambda e:setattr(self,'stop_hover',False),add='+')
        c.tag_bind('mic','<Button-1>',lambda e:self.mic())
        for tag in ('mic','character','send','stop'):
            c.tag_bind(tag,'<Enter>',lambda e:c.configure(cursor='hand2'))
            c.tag_bind(tag,'<Leave>',lambda e:c.configure(cursor=''))
        c.tag_bind('stop','<Button-1>',lambda e:self.app.stop())
        c.bind('<ButtonPress-1>',self.press)
        c.bind('<B1-Motion>',self.move)
        c.bind('<ButtonRelease-1>',self.release)
        c.bind('<Button-3>',lambda e:self.menu(e))

    def menu(self,event):
        menu=tk.Menu(self.window,tearoff=False,bg=INK,fg=WHITE,activebackground=PINK,activeforeground=INK)
        menu.add_command(label='Open companion',command=self.app.show)
        menu.add_command(label='Switch to the desktop pet',command=lambda:self.app.switch_mini_style('pet'))
        menu.add_command(label='Attach a picture…',command=self.app.attach_picture)
        menu.add_command(label='Generate an image…',command=self.app.open_image_studio)
        menu.add_command(label='Settings',command=lambda:(self.app.show(),self.app.open_settings()))
        menu.add_command(label='Hide to tray',command=self.app.hide)
        menu.add_command(label='Quit Saber',command=self.app.close)
        try:menu.tk_popup(event.x_root,event.y_root)
        finally:menu.grab_release()

    def press(self,event):
        self.react_until=time.monotonic()+.65
        self.dragged=False
        self.origin=(event.x_root,event.y_root,self.window.winfo_x(),self.window.winfo_y())
        self.press_character=bool(self.canvas.find_withtag('current') and 'character' in self.canvas.gettags('current'))

    def move(self,event):
        if not hasattr(self,'origin'):return
        sx,sy,x,y=self.origin
        dx,dy=event.x_root-sx,event.y_root-sy
        if abs(dx)+abs(dy)>5:
            self.dragged=True
            self.window.geometry(f'{x+dx:+d}{y+dy:+d}')

    def release(self,event):
        if self.dragged:
            self.app.settings['mini_position']=[self.window.winfo_x(),self.window.winfo_y()]
        elif getattr(self,'press_character',False):
            if getattr(self,'bursting',False):return
            self.bursting=True
            def opened():
                self.bursting=False
                self.app.show()
                glitch_in(self.app.root)
            try:
                self.glitch_burst(event.x,event.y,opened)
            except Exception:
                opened()

    def roam(self,animated):
        """Glitch slices gliding across the speech bubble."""
        import random
        c=self.canvas
        bars=getattr(self,'roamers',[])
        alive=[]
        for bar in bars:
            bar['x']+=bar['vx'];bar['life']-=1
            if bar['life']<=0 or not animated or bar['x']>330 or bar['x']+bar['w']<10:
                c.delete(bar['id']);continue
            if random.random()<0.15:bar['x']+=random.choice((-20,20))
            x=max(12,bar['x']);right=min(328,bar['x']+bar['w'])
            if right<=x:c.delete(bar['id']);continue
            c.coords(bar['id'],x,bar['y'],right,bar['y']+bar['h'])
            c.itemconfigure(bar['id'],fill=random.choice((PINK,CYAN,'#ff2a3c')) if random.random()<0.25 else bar['color'])
            alive.append(bar)
        if animated and len(alive)<4 and random.random()<0.12:
            w=random.randint(20,110);right_way=random.random()<0.6
            bar={'w':w,'h':random.choice((1,2)),'y':random.choice((6,7,150,151)),'x':12-w if right_way else 328,
                 'vx':random.uniform(5,16)*(1 if right_way else -1),'life':random.randint(8,20),'color':random.choice((PINK,CYAN,GOLD))}
            bar['id']=c.create_rectangle(0,0,0,0,fill=bar['color'],outline='',tags='roam')
            alive.append(bar)
        self.roamers=alive

    def glitch_burst(self,x,y,then):
        """Cyberpunk pop: neon star, light rays, glitch bars and sparks, then `then()`."""
        import random
        c=self.canvas
        tag='burst'
        frames=16
        def star(cx,cy,r,spin):
            points=[]
            for i in range(16):
                radius=r if i%2==0 else r*0.38
                angle=spin+i*math.pi/8
                points+= [cx+math.cos(angle)*radius, cy+math.sin(angle)*radius]
            return points
        def frame(i):
            try:
                c.delete(tag)
                p=i/frames
                # rays
                for k in range(12):
                    angle=k*math.pi/6+p*0.6
                    inner=18+p*30;outer=inner+20+p*70
                    color=(CYAN,PINK,GOLD)[k%3]
                    c.create_line(x+math.cos(angle)*inner,y+math.sin(angle)*inner,
                                  x+math.cos(angle)*outer,y+math.sin(angle)*outer,
                                  fill=color,width=2 if k%2 else 1,tags=tag)
                # star: offset pink/cyan copies for a chromatic split, white core
                size=10+math.sin(min(1,p*1.6)*math.pi/2)*46*(1-p*0.35)
                spin=p*1.4
                split=4*(1-p)
                c.create_polygon(star(x-split,y,size,spin),fill='',outline=PINK,width=2,tags=tag)
                c.create_polygon(star(x+split,y,size,spin),fill='',outline=CYAN,width=2,tags=tag)
                c.create_polygon(star(x,y,size*0.55,spin),fill='#ff2a3c' if i<frames*0.5 else GOLD,outline='',tags=tag)
                # glitch bars across the panel
                if i<frames-3:
                    for _ in range(5):
                        top=random.randint(10,520);height=random.choice((2,3,5,8))
                        left=random.randint(0,200);width=random.randint(40,200)
                        c.create_rectangle(left,top,left+width,top+height,fill=random.choice((PINK,CYAN,'#ff2a3c')),outline='',tags=tag)
                # sparks flying out
                for k in range(10):
                    angle=k*2.4
                    dist=20+p*110
                    sx=x+math.cos(angle)*dist;sy=y+math.sin(angle)*dist
                    c.create_rectangle(sx,sy,sx+3,sy+3,fill=(GOLD,CYAN,PINK)[k%3],outline='',tags=tag)
                c.tag_raise(tag)
                if i<frames:
                    self.window.after(26,lambda:frame(i+1))
                else:
                    c.delete(tag)
                    then()
            except tk.TclError:
                then()
        frame(0)

    def show(self):
        position=self.app.settings.get('mini_position')
        if isinstance(position,list) and len(position)==2 and all(type(v)is int for v in position):
            self.window.geometry(f'340x540{position[0]:+d}{position[1]:+d}')
        self.visible=True
        from .shell_identity import taskbar_window
        taskbar_window(self.window)
        self.window.deiconify()
        self.window.attributes('-topmost',self.app.layer_topmost)
        keep_visible(self.window)

    def hide(self):
        self.visible=False
        self.window.withdraw()

    def bars_tick(self):
        """Sound bars behind her, 30 fps while sound plays, a slow check otherwise."""
        try:
            vibe=getattr(self.app,'vibe',None)
            if self.visible and vibe is not None and (vibe.sound or self.bars is not None):
                if self.bars is None:
                    from .vibe import BarPainter
                    self.bars=BarPainter(self.canvas)
                drawn=self.bars.paint(vibe,(34,300,272,168))
                if drawn:
                    self.canvas.tag_lower('soundbars')
                self.window.after(33 if drawn or vibe.sound else 250,self.bars_tick)
                return
        except Exception as error:
            print('mini sound bars failed:',error)
            self.bars=None
        self.window.after(250,self.bars_tick)

    def send(self):
        if self.app.busy or self.app.listening or not self.app.engine.ready:return
        text=self.entry.get().strip()
        if not text and self.app.attached_image:text='Describe this picture.'
        if not text:return
        self.app.input.configure(state='normal')
        self.app.input.delete('1.0','end')
        self.app.input.insert('1.0',text)
        self.app.submit()
        if self.app.busy:self.entry.delete(0,'end')

    def mic(self):
        if self.app.mic_session_active or not self.app.audio_muted:
            self.app.mute_audio()
        elif self.app.engine.ready:
            self.app.microphone(auto_send=True)

    def update(self):
        if not self.visible:return
        app=self.app
        self.canvas.itemconfigure(self.audio_label,text='MUTED' if app.audio_muted else 'MUTE')
        scan_on=bool(app.settings.get('scan_frame_on'))
        if getattr(self,'_scan_on',None)!=scan_on:
            self._scan_on=scan_on
            self.scan_button.configure(text='\u25CE SCAN ON' if scan_on else '\u25CE SCAN',bg=PINK if scan_on else INK,fg=INK if scan_on else PINK)
        self.canvas.itemconfigure(self.mic_slash,state='normal' if app.audio_muted else 'hidden')
        state='LISTENING' if app.listening else 'THINKING' if app.busy else 'ONLINE' if app.engine.ready else 'LOADING'
        text=next((m['content'] for m in reversed(app.history) if m['role']=='assistant' and m['content']),"I'm here. Stay a while.")
        if app.busy and app.history and not app.history[-1]['content']:text='One moment…'
        if app.listening:text=app.status.get()
        if app.notice.get() and app.failed:text=app.notice.get()
        if app.attached_image and not app.busy:text=app.notice.get()
        if text!=self.last_text:
            if not app.busy:self.react_until=time.monotonic()+1.1
            self.reply.configure(state='normal');self.reply.delete('1.0','end');self.reply.insert('1.0',text)
            self.reply.configure(state='disabled')
            if app.busy:self.reply.see('end')
            self.last_text=text
        if state!=self.last_state:
            self.canvas.itemconfigure(self.state,text=state)
            self.entry.configure(state='normal' if app.engine.ready and not app.busy and not app.listening else 'disabled')
            self.last_state=state
        t=time.monotonic()-self.started
        animated=app.settings.get('animated_background',True)
        reaction=max(0,self.react_until-time.monotonic()) if animated else 0
        x=170+(math.sin(t*1.1)*1.5 if animated else 0)
        y=342+(math.sin(t*1.8)*2 if animated else 0)-abs(math.sin(reaction*9))*4
        if animated and hasattr(app,'motion_offset'):
            mx,my=app.motion_offset();x+=mx;y+=my
        self.canvas.coords(self.character,x,y)
        for i,dot in enumerate(self.thought_dots):
            dx=236+i*10;dy=250-(max(0,math.sin(t*7-i))*3 if animated else 0)
            self.canvas.coords(dot,dx-2,dy-2,dx+2,dy+2)
            self.canvas.itemconfigure(dot,state='normal' if app.busy else 'hidden')
        for i,spark in enumerate(self.sparks):
            self.canvas.coords(spark,130+i*28,285-(1-reaction)*28-i%2*13)
            self.canvas.itemconfigure(spark,state='normal' if reaction>0 else 'hidden')
        self.roam(animated)
        glow=PINK if app.listening else '#f2ede4' if animated and math.sin(t*2)>0 else '#1f1f29'
        # STOP box: lit and pulsing while a task runs, dim when idle, filled on hover
        if app.busy or app.listening:
            hot=self.stop_hover or (animated and math.sin(t*5)>0)
            self.canvas.itemconfigure(self.stop_box,outline=PINK,fill=PINK if self.stop_hover else ('#3a1218' if hot else INK))
            self.canvas.itemconfigure(self.stop_label,fill=INK if self.stop_hover else PINK)
        else:
            self.canvas.itemconfigure(self.stop_box,outline='#55525c',fill=INK)
            self.canvas.itemconfigure(self.stop_label,fill='#55525c')
        self.canvas.itemconfigure(self.mic_glow,outline=glow)
        # Brief scan-line glitch, with no rapid full-panel flashing.
        glitch=animated and (app.listening or t%7<.35)
        self.canvas.itemconfigure(self.scan,state='normal' if glitch else 'hidden')
        self.canvas.coords(self.scan,143,486+(t*65)%37,197,486+(t*65)%37)


def glitch_in(window):
    """Quick neon flicker as a window appears (alpha flashes + tiny position jitter)."""
    try:
        x,y=window.winfo_x(),window.winfo_y()
    except tk.TclError:
        return
    steps=[(0.25,3),(0.9,-2),(0.4,0),(1.0,2),(0.7,-1),(1.0,0)]
    def step(i=0):
        try:
            alpha,dx=steps[i]
            window.attributes('-alpha',alpha)
            window.geometry(f'{x+dx:+d}{y:+d}')
            if i+1<len(steps):window.after(40,lambda:step(i+1))
            else:window.attributes('-alpha',1.0);window.geometry(f'{x:+d}{y:+d}')
        except tk.TclError:
            pass
    step()
