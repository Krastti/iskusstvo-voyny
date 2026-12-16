import type {State} from "./types";
type Draw = (x:number,y:number,z:number,w:number,h:number,d:number,color:number,yaw?:number) => void;

// All positions are board cells; each brief gesture is keyed by a server tick.
// Do not extrapolate hidden endpoints, even if a stale packet still has them.
export function actions(s:State, tick:number, palette:number[][], draw:Draw) {
  for(const event of s.flashes) {
    const {pos, from, kind, side}=event;
    if(s.fog[pos]!=="2" || (from!=null && s.fog[from]!=="2")) continue;
    const age=(tick-event.tick)/s.hz;
    const x=pos%s.size, z=Math.floor(pos/s.size);
    if(side<0) {
      // An anonymous board flash, visible only where the server witnessed it.
      // Keep at least a third of a second of readable animation even at ×8.
      const f=age/Math.max(1,s.speed*.35);
      if(f<0 || f>=1)continue;
      const violet=kind==="fusion", gold=kind==="sun";
      const tint=violet ? 0xc870ff : gold ? 0xffc539 : kind==="pulse" ? 0x7af9ff : 0xff6d3e;
      const rays=violet ? 28 : gold ? 22 : 14;
      for(let i=0;i<rays;i++) {
        const a=i*2*Math.PI/rays, r=f*(violet ? 3.8 : gold ? 2.8 : 1.8);
        const d=(gold || violet ? .53 : .36)*(1-f);
        draw(x+Math.cos(a)*r,.33+Math.sin(f*Math.PI)*(1+i%3)*.51,
             z+Math.sin(a)*r,d,d,d,i%2 ? tint : violet ? 0x9feaff : 0xffebb2);
        if(violet)draw(x+Math.cos(a)*r*.58,.18,z+Math.sin(a)*r*.58,d,.085,d,0xf6e4ff);
      }
      continue;
    }
    if(age<0 || age>=1)continue;
    const color=palette[side][0];
    if(kind==="fall"){
      // A low, spreading pile of faction-coloured blocks, fading to nothing.
      for(let j=0;j<6;j++){
        const a=j*Math.PI/3, r=.14+age*.53, d=.26*(1-age);
        draw(x+Math.cos(a)*r,.05+(.55+.16*(j%3))*(1-age)**2,
          z+Math.sin(a)*r,d,d,d,j%2?color:0x454954,a+age*2);
      }
      continue;
    }
    if(kind==="heal"){
      const a=.23*(1-age);
      draw(x,.54+age,z,a,.06,.065,0x88ffb6);
      draw(x,.54+age,z,.06,a,.065,0x88ffb6);
      continue;
    }
    if(kind==="support"){
      for(let j=0;j<16;j++){
        const a=j*Math.PI/8, r=2*age;
        draw(x+Math.cos(a)*r,.66*(1-age),z+Math.sin(a)*r,.22,.11,.08,0x66fff1,-a);
      }
      continue;
    }
    if(from==null) continue;
    const ox=from%s.size, oz=Math.floor(from/s.size);
    const dx=x-ox, dz=z-oz, yaw=Math.atan2(dx,dz);
    const progress=age/.4;
    if(kind==="melee" && progress<1){
      // A sweeping crescent rather than a second projectile.
      for(let j=0;j<5;j++){
        const a=yaw-1.1+2.2*progress-j*.17;
        draw(ox+Math.sin(a)*.69,.49+j*.025,oz+Math.cos(a)*.69,.20,.08,.08,
          j===0?0xfffcde:color,a);
      }
    } else if (kind==="ranged" && progress<1) {
      for(let j=0;j<3;j++){
        const p=Math.max(0,progress-.055*j);
        draw(ox+dx*p,.55,oz+dz*p,.13-j*.03,.12-j*.025,.29,j?color:0xfff6b4,yaw);
      }
    }
    // A compact contact star at the destination is distinct from a fall.
    const impact=(age-.32)/.43;
    if(impact>=0 && impact<1){
      for(let j=0;j<5;j++){
        const a=j*2*Math.PI/5, r=.07+.46*impact;
        draw(x+Math.sin(a)*r,.49+.43*impact,z+Math.cos(a)*r,.09,.08,.25*(1-impact),
          j%2?0xffbb60:0xfff2d4,a);
      }
    }
  }
}
