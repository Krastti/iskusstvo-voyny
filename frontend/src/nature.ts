// Cosmetic voxels only. Emit to existing batched mesh writers; none of these
// shapes owns a scene node, click target, vision radius, or pathfinding state.
import type { State } from "./types";

export type Paint = (x:number,y:number,z:number,w:number,h:number,d:number,color:number,yaw?:number) => void;

const copses = [
  [0x113e36, 0x155643, 0x287655, 0x599550],
  [0x123d35, 0x244f37, 0x41733f, 0x68934c],
  [0x0c3e3a, 0x155544, 0x207058, 0x3e9166],
  [0x123743, 0x164f4d, 0x357366, 0x56905e],
];
const taiga = [0x183648, 0x20515a, 0x33716f, 0xbde2e5];

// Uncuttable trees stand shoulder to shoulder. Cool, shaded branches, no
// ribbon. At distance, collapse to the canopy and crown without opening gaps.
export function canopy(box:Paint, x:number, z:number, snow:boolean, roll:number, variation:number, close:boolean) {
  const palette = snow ? taiga : copses[Math.floor(variation * copses.length)];
  const fir = snow || variation < .48;
  const h = (fir ? 1.18 : 1.09) + roll * .64;
  const cx = x + (variation-.5)*.14, cz = z + (roll-.5)*.16;
  if (!close) {
    box(cx,h*.34,cz,1.03,h*.68,1.03,palette[1]);
    box(cx,h*.79,cz,fir?.57:.77,h*.32,fir?.57:.77,palette[3]);
    return;
  }
  box(cx,h*.18,cz,.20,h*.36,.20,0x513b2c);
  if (fir) {
    box(cx,h*.36,cz,1.03,h*.29,1.01,palette[0]);
    box(cx,h*.55,cz,.85,h*.21,.86,palette[1]);
    box(cx,h*.72,cz,.60,h*.21,.60,palette[2]);
    box(cx,h*.87,cz,.39,h*.16,.39,palette[3]);
    box(cx,h*.99,cz,.19,h*.13,.19,snow ? 0xf6ffff : palette[3]);
    if (snow) {
      box(cx,h*.65,cz,.80,h*.07,.81,0xa9d2dc);
      box(cx,h*.81,cz,.57,h*.07,.56,0xd3edf1);
    }
  } else {
    box(cx,h*.39,cz,1.02,h*.30,1.04,palette[0]);
    box(cx-.13,h*.61,cz+.08,.79,h*.34,.93,palette[1]);
    box(cx+.24,h*.65,cz-.15,.63,h*.41,.76,palette[2]);
    box(cx-.07,h*.84,cz,.79,h*.21,.69,palette[2]);
    box(cx+.03,h*.97,cz-.08,.48,h*.10,.43,palette[3]);
  }
}

const flowers = [0xffc539, 0xfc805b, 0xffead1, 0xe7a7ff];
export function meadow(box:Paint,x:number,z:number,roll:number,detail:number) {
  const color=flowers[Math.floor(detail*flowers.length)], h=.12+.08*roll;
  box(x,h/2,z,.046,h,.045,0x385c38);
  box(x+.051,h*.47,z,.12,.052,.059,0x99cc63,.26);
  box(x,h,z,.143,.066,.094,color);
  box(x,h+.027,z,.071,.047,.142,color);
  box(x,h+.052,z,.055,.033,.052,0xffdb62);
  if (detail>.65) box(x-.13,h*.59,z+.11,.084,.093,.092,color);
}

type Animal = NonNullable<State["wildlife"]>[number];
type Pose = {pos:number; from:number; start:number; yaw:number; kind:Animal["kind"]};

// Interpolate only a known, one-square step. Forget a pose immediately on
// loss of sight, even if a stale packet still carries the animal.
export class Wildlife {
  private poses=new Map<number,Pose>();

  update(s:State, fresh:boolean) {
    const next=new Map<number,Pose>();
    for(const {id,pos,kind} of s.wildlife ?? []) {
      if(s.fog[pos]!=="2") continue;
      const prev=fresh ? undefined : this.poses.get(id);
      if(prev && prev.pos===pos) {
        if(s.fog[prev.from]!=="2") prev.from=pos;
        next.set(id,prev);
        continue;
      }
      const from=prev?.pos ?? pos;
      const dx=pos%s.size-from%s.size, dz=Math.floor(pos/s.size)-Math.floor(from/s.size);
      const step=Math.abs(dx)+Math.abs(dz)===1 && s.fog[from]==="2";
      next.set(id,{pos,kind,from:step ? from : pos,start:s.tick,
        yaw:step ? Math.atan2(dx,dz) : (id%4)*Math.PI/2});
    }
    this.poses=next;
  }

  draw(s:State, tick:number, box:Paint, cx:number, cz:number, spanX:number, spanY:number, detail:boolean) {
    let count=0;
    for(const [id,p] of this.poses) {
      const col=p.pos%s.size, row=Math.floor(p.pos/s.size);
      if(Math.abs(col-cx-row+cz)>spanX || Math.abs(col-cx+row-cz)>spanY)continue;
      const f=Math.min(1,Math.max(0,(tick-p.start)/s.hz));
      const x=col+(p.from%s.size-col)*(1-f), z=row+(Math.floor(p.from/s.size)-row)*(1-f);
      const bob=p.pos===p.from ? 0 : .055*Math.abs(Math.sin(2*Math.PI*f));
      const nod=.014*Math.sin(tick/s.hz*2+id);
      model(box,p.kind,x,z,p.yaw,bob,nod,detail);
      count++;
    }
    return count;
  }
}

// A neutral, unbadged menagerie: red comb and tail, pink snout, silver
// pointed ears and tail, or the bear's rounded humped back and blunt muzzle.
function model(box:Paint,kind:Animal["kind"],x:number,z:number,yaw:number,bob:number,nod:number,detail:boolean) {
  const c=Math.cos(yaw), s=Math.sin(yaw);
  const local=(u:number,y:number,v:number,w:number,h:number,d:number,col:number)=>
    box(x+u*c+v*s,y+bob,z+v*c-u*s,w,h,d,col,yaw);
  const hen=kind==="hen", pig=kind==="pig", bear=kind==="bear";
  const coat=hen ? 0xfff4da : pig ? 0xf3a491 : bear ? 0x7b4d38 : 0x85939d;
  const dark=hen ? 0xd57029 : pig ? 0xb96666 : bear ? 0x483126 : 0x435363;
  const w=hen?.29:pig?.43:bear?.56:.35, h=hen?.24:pig?.33:bear?.49:.29;
  const d=hen?.36:pig?.54:bear?.71:.55, base=hen?.11:pig?.095:.15;
  box(x,.02,z,w+.055,.02,d+.06,0x35463c,yaw);
  local(0,base+h/2,0,w,h,d,coat);
  const face=hen?.435:pig?.305:bear?.525:.455;
  const y=face+nod, v=d*.47;
  const head=hen?.20:pig?.30:bear?.36:.27;
  if(bear)local(0,.565,.06,.47,.23,.43,coat);
  local(0,y,v,head,head*.86,head*.85,coat);
  if(hen) {
    local(0,y+.112,v,.067,.095,.15,0xec4337);
    local(0,y,v+.109,.082,.054,.084,0xffad29);
    local(0,.335,-.163,.153,.143,.103,0xffdfaf);
  } else {
    local(0,y-.039,v+head*.48,head*.68,.122,.138,pig?0xffc4b8:bear?0xc59163:0xd9e1d7);
    if(!pig)local(0,y-.012,v+head*.48+.061,.063,.065,.037,0x22292c);
    for(const i of [-1,1]) {
      local(i*head*.413,y+head*.44,v-.046,head*.31,pig?.085:bear?.12:.17,head*.33,dark);
      if(pig && detail)local(i*.042,y-.04,v+head*.48+.07,.027,.039,.018,dark);
    }
    if(!bear&&!pig) {
      local(0,.33,-.333,.144,.139,.24,dark);
      local(0,.282,-.441,.127,.10,.12,0xdde8e9);
    }
    if(pig)local(0,.28,-.291,.073,.085,.081,0xffcabe);
  }
  if(!detail)return;
  for(const i of [-1,1]) {
    local(i*head*.31,y+.021,v+head*.43,.039,.043,.027,0x242729);
    if(hen) {
      local(i*.14,.25,-.028,.075,.119,.19,0xf5c990);
      local(i*.081,.07,0,.043,.13,.075,dark);
    } else for(const j of [-1,1])local(i*w*.34,base*.57,j*d*.34,w*.23,base*1.14,w*.25,dark);
  }
}
