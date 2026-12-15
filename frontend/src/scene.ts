import * as T from "three";
import type { Building, Entity, Kind, Point, State } from "./types";

type Part = [x:number, y:number, z:number, w:number, h:number, d:number, paint?:number, shape?:number, yaw?:number];
// Paints: 0 faction, 1 pale, 2 armour, 3 warm ore, 4 lavender crystal.
const art: Record<Kind, Part[]> = {
  hq: [[0,.09,0,.92,.17,.92,2],[0,.32,0,.77,.35,.66],[0,.55,-.10,.59,.22,.52,1],[0,.72,-.12,.33,.15,.34],[0,.80,-.12,.14,.12,.14,1,1],[0,.23,.35,.31,.20,.03,2],[-.34,.4,.32,.13,.48,.12,2],[.34,.4,.32,.13,.48,.12,2]],
  depot: [[0,.10,0,.81,.19,.81,2],[-.20,.31,0,.34,.41,.62],[.20,.30,0,.34,.38,.62],[-.2,.53,0,.32,.05,.62,1],[.2,.50,0,.32,.05,.62,1],[0,.23,.34,.38,.07,.07,2]],
  house: [[0,.07,0,.76,.14,.66,2],[0,.26,0,.61,.29,.49],[0,.45,0,.74,.18,.59,1,2,Math.PI/4],[0,.23,.26,.17,.14,.03,2]],
  factory: [[0,.10,0,.89,.17,.84,2],[0,.33,-.12,.73,.41,.52],[0,.33,.16,.50,.31,.22,2],[0,.16,.37,.45,.10,.27,1],[-.25,.64,-.25,.15,.28,.14,2],[-.25,.79,-.25,.15,.06,.14,1],[.22,.55,-.24,.21,.08,.2,1]],
  lab: [[0,.09,0,.79,.18,.75,2],[0,.32,0,.62,.31,.63],[0,.58,0,.50,.38,.50,1,1],[0,.53,0,.54,.10,.54,4,1],[-.28,.32,.20,.11,.26,.11,2],[.28,.32,.20,.11,.26,.11,2]],
  worker: [[0,.18,0,.31,.24,.34],[-.19,.13,0,.12,.16,.37,2],[.19,.13,0,.12,.16,.37,2],[0,.32,.04,.16,.13,.17,1],[0,.12,-.23,.26,.11,.15,2]],
  scout: [[0,.18,0,.36,.19,.46,0,2],[0,.29,-.06,.15,.15,.17,1],[-.21,.17,.06,.20,.07,.23,2],[.21,.17,.06,.20,.07,.23,2]],
  guard: [[0,.21,0,.44,.33,.35],[-.24,.22,0,.10,.32,.43,2],[.24,.22,0,.10,.32,.43,2],[0,.44,0,.22,.15,.21,1]],
  runner: [[0,.20,0,.22,.21,.46],[-.16,.15,.06,.13,.14,.28],[.16,.15,.06,.13,.14,.28],[0,.34,-.13,.14,.12,.18,1]],
  medic: [[0,.26,0,.45,.23,.43],[0,.4,0,.16,.04,.34,1],[0,.4,0,.34,.04,.12,1],[-.17,.12,0,.12,.11,.32,2],[.17,.12,0,.12,.11,.32,2]],
  heavy: [[0,.20,0,.49,.25,.49],[-.24,.14,0,.17,.19,.57,2],[.24,.14,0,.17,.19,.57,2],[0,.39,0,.36,.24,.36],[0,.54,0,.21,.08,.21,1]],
  ore: [[0,.11,0,.72,.16,.60,2,1],[-.17,.26,.07,.28,.45,.28,3,1,.4],[.16,.23,-.13,.32,.38,.25,3,1,1],[.21,.14,.18,.23,.25,.22,3,1,.7]],
  crystal: [[0,.11,0,.74,.15,.68,2,1],[0,.35,-.10,.28,.63,.24,4,1,.4],[-.22,.21,.10,.19,.37,.22,4,1,1],[.20,.26,.10,.22,.49,.20,4,1,.7]],
};
const buildings = new Set<Kind>(["hq","house","depot","lab","factory"]);
const isNode = (k:Kind) => k === "ore" || k === "crystal";
const limit = (v:number,lo:number,hi:number) => lo>hi ? (lo+hi)/2 : Math.max(lo,Math.min(hi,v));
const hash = (i:number) => ((Math.imul(i ^ 0x78a54aa3,1597334677) >>> 9) % 4096) / 4096;
const palettes = [[0x38cabb,0xd4fff1],[0xe58a50,0xffe6bc]];
const rockPalette = [0x829694,0x566663,0x364b48,0xecc268,0xa582f3];

type Track = { e: Entity; from:Point; start:number; duration:number; at:Point; yaw:number; first:number[]; indicator:number[]; };
export class Battlefield {
  private scene = new T.Scene();
  private camera = new T.OrthographicCamera();
  private renderer:T.WebGLRenderer;
  private observer:ResizeObserver;
  private raf=0;
  private dead=false;
  private look:Point=[9,32];
  private scale=10;
  private width=1;
  private height=1;
  private match="";
  private paused=false;
  private tracks = new Map<number,Track>();
  private selected = new Set<number>();
  private walls = new Set<number>();
  private fog="";
  private groundPixels=new Uint8Array(64*64*4);
  private groundTexture=new T.DataTexture(this.groundPixels,64,64);
  private groundDirty=true;
  private drawBounds:[Point,Point]=[[0,0],[63,63]];
  private software=false;
  private rocks:T.InstancedMesh;
  private pieces:T.InstancedMesh[];
  private pads:T.InstancedMesh;
  private indicators:T.InstancedMesh;
  private ghost:T.InstancedMesh;
  private marker:T.InstancedMesh;
  private markAt:Point|null=null;
  private markStart=0;
  private dirty=true;
  private animated=false;
  private tr = new T.Object3D();
  private c = new T.Color();
  private used:number[]=[0,0,0];
  private indicUsed=0;
  private padUsed=0;
  private shadowColor=0x203332;
  private geometries:T.BufferGeometry[];
  private materials:T.Material[];
  constructor(private canvas:HTMLCanvasElement) {
    this.renderer = new T.WebGLRenderer({canvas,alpha:false,antialias:false,powerPreference:"high-performance"});
    const gl=this.renderer.getContext();
    const debug=gl.getExtension("WEBGL_debug_renderer_info");
    this.software=!!debug && /swiftshader|llvmpipe|softpipe|software/i.test(String(gl.getParameter(debug.UNMASKED_RENDERER_WEBGL)));
    this.renderer.setClearColor(0x101c20);
    this.renderer.outputColorSpace=T.SRGBColorSpace;
    const lit=new T.MeshLambertMaterial();
    const flat=new T.MeshBasicMaterial();
    this.materials=[lit,flat];
    const box=new T.BoxGeometry(1,1,1);
    const jewel=new T.CylinderGeometry(.13,.5,1,5);
    const wedge=new T.CylinderGeometry(0,.70,1,4);
    const disc=new T.CircleGeometry(.5,12).rotateX(-Math.PI/2);
    const rim=new T.RingGeometry(.39,.5,32).rotateX(-Math.PI/2);
    this.geometries=[box,jewel,wedge,disc,rim];
    const hemi=new T.HemisphereLight(0xfff6df,0x718880,2.1);
    const sun=new T.DirectionalLight(0xffe6b5,2.1);
    sun.position.set(-15,22,9);
    this.scene.add(hemi,sun);
    const mesh=(g:T.BufferGeometry,m:T.Material,n:number) => {
      const o=new T.InstancedMesh(g,m,n);
      o.instanceMatrix.setUsage(T.DynamicDrawUsage);
      o.frustumCulled=false;
      o.count=0;
      this.scene.add(o);
      return o;
    };
    this.groundTexture.colorSpace=T.SRGBColorSpace;
    const floorGeometry=new T.PlaneGeometry(64,64).rotateX(-Math.PI/2);
    // Plane UVs run north to south opposite the map array.
    const textureUV=floorGeometry.attributes.uv;
    for(let i=0;i<textureUV.count;i++) textureUV.setY(i,1-textureUV.getY(i));
    const floorMaterial=new T.MeshBasicMaterial({map:this.groundTexture});
    floorMaterial.onBeforeCompile=shader=>{
      shader.fragmentShader=shader.fragmentShader.replace("#include <map_fragment>", `
        #include <map_fragment>
        vec2 cell = fract(vMapUv * 64.0);
        vec2 edge = min(cell, 1.0 - cell);
        float line = 1.0 - smoothstep(0.0, 0.045, min(edge.x, edge.y));
        diffuseColor.rgb *= 1.0 - line * 0.24;
      `);
    };
    this.geometries.push(floorGeometry);this.materials.push(floorMaterial);
    const floor=new T.Mesh(floorGeometry,floorMaterial);
    floor.position.set(31.5,-.01,31.5); this.scene.add(floor);
    this.rocks=mesh(jewel,lit,8192);
    const cap=8192;
    this.pieces=[mesh(box,lit,cap),mesh(jewel,lit,cap),mesh(wedge,lit,cap)];
    this.pads=mesh(disc,flat,4096);
    this.indicators=mesh(box,flat,12288);
    this.ghost=mesh(box,lit,12);
    this.marker=mesh(rim,flat,1);
    this.observer=new ResizeObserver(()=>this.resize());
    this.observer.observe(canvas);
    this.resize();
    this.ground();
    this.raf=requestAnimationFrame(this.frame);
  }
  private draw(o:T.InstancedMesh,i:number,x:number,h:number,z:number,w:number,v:number,d:number, color:number|T.Color, yaw=0) {
    this.tr.position.set(x,h,z);
    this.tr.scale.set(w,v,d);
    this.tr.rotation.y=yaw;
    this.tr.updateMatrix();
    o.setMatrixAt(i,this.tr.matrix);
    o.setColorAt(i,typeof color === "number" ? this.c.setHex(color) : color);
  }
  private upload(o:T.InstancedMesh, count=o.count) {
    o.count=count;
    if(!count) return;
    for(const attribute of [o.instanceMatrix,o.instanceColor]){
      if(!attribute) continue;
      attribute.clearUpdateRanges();
      attribute.addUpdateRange(0,count*attribute.itemSize);
      attribute.needsUpdate=true;
    }
  }
  private resize() {
    this.width=Math.max(1,this.canvas.clientWidth);
    this.height=Math.max(1,this.canvas.clientHeight);
    this.renderer.setPixelRatio(this.software ? .85 : Math.min(window.devicePixelRatio || 1,1.5));
    this.renderer.setSize(this.width,this.height,false);
    this.view();
  }
  private view() {
    this.scale=Math.min(this.scale,32*this.height/this.width);
    const halfY=this.scale, halfX=halfY*this.width/this.height;
    this.look=[limit(this.look[0],halfX-.5,63.5-halfX),limit(this.look[1],halfY/.8-.5,63.5-halfY/.8)];
    this.camera.left=-halfX; this.camera.right=halfX;
    this.camera.top=halfY; this.camera.bottom=-halfY;
    this.camera.near=.1; this.camera.far=180;
    this.camera.position.set(this.look[0],64,this.look[1]+48);
    this.camera.lookAt(this.look[0],0,this.look[1]);
    this.camera.updateProjectionMatrix(); this.camera.updateMatrixWorld();
    this.drawBounds=this.bounds();
    this.groundDirty=true;
    this.dirty=true;
  }
  private ground() {
    const t=new T.Color(), f=new T.Color();
    let rocks=0;
    const [[left,north],[right,south]]=this.drawBounds;
    for(let i=0;i<4096;i++){
      const x=i%64,z=i>>6, v=this.fog[i] ?? "0";
      const rock=this.walls.has(i) && v!=="0";
      const roll=hash(i+1), patch=Math.sin(x*.31)*Math.cos(z*.27);
      if(v==="0") t.setHex(0x172b32).multiplyScalar(.78+roll*.20);
      else {
        t.setHex(rock ? 0x495951 : 0x53766b);
        t.lerp(f.setHex(0x79916a),limit(.14 + patch*.21 + roll*.22,0,1));
        if(v==="1") t.multiplyScalar(.47);
      }
      t.multiplyScalar(1.40).convertLinearToSRGB();
      const p=i*4;
      this.groundPixels[p]=Math.round(limit(t.r,0,1)*255);
      this.groundPixels[p+1]=Math.round(limit(t.g,0,1)*255);
      this.groundPixels[p+2]=Math.round(limit(t.b,0,1)*255);
      this.groundPixels[p+3]=255;
      if(rock && x>=left-2 && x<=right+2 && z>=north-2 && z<=south+2){
        const dim=v==="1"?.42:1;
        const c=new T.Color(0x798671).multiplyScalar(dim);
        this.draw(this.rocks,rocks++,x,.22+roll*.12,z,.88,.53+roll*.26,.85,c,roll*4);
        this.draw(this.rocks,rocks++,x+.27,.14,z-.23,.36,.34,.43,c.multiplyScalar(.84),roll*9);
      }
    }
    this.groundTexture.needsUpdate=true;
    this.groundDirty=false;
    this.upload(this.rocks,rocks);
    this.dirty=true;
  }
  update(s:State):void {
    const now=performance.now();
    const changed=this.match!==s.match;
    this.paused=s.paused;
    if(changed){
      this.match=s.match; this.tracks.clear(); this.selected.clear(); this.markAt=null;
      this.look=s.options.mode==="watch"?[31,32]:[9,32];
      this.scale=s.options.mode==="watch"?11:5.8;
      this.view();
    }
    if(changed || s.fog!==this.fog || this.walls.size!==s.walls.length || s.walls.some(i=>!this.walls.has(i))){
      this.fog=s.fog; this.walls=new Set(s.walls); this.ground();
    }
    const previous=this.tracks;
    this.tracks=new Map();
    for(const e of s.entities){
      const o=previous.get(e.id);
      if(o && (o.e.pos[0]!==e.pos[0] || o.e.pos[1]!==e.pos[1])){
        o.from=this.location(o,now);
        o.duration=250/Math.max(.5,s.speed);
        if(Math.hypot(e.pos[0]-o.from[0],e.pos[1]-o.from[1])>2.5) o.duration=0;
        o.start=now;
        o.yaw=Math.atan2(-(e.pos[0]-o.from[0]),-(e.pos[1]-o.from[1]));
      }
      if(o){o.e=e; this.tracks.set(e.id,o);}
      else this.tracks.set(e.id,{e,from:e.pos,at:e.pos,start:now,duration:0,yaw:e.side===1 ? -Math.PI/2 : Math.PI/2,first:[],indicator:[]});
    }
    this.dirty=true;
    this.repaint(now,true);
  }
  private location(t:Track,now:number):Point {
    const f=this.paused || !t.duration ? 1 : Math.min(1,(now-t.start)/t.duration);
    return f>=1 ? t.e.pos : [t.from[0]+(t.e.pos[0]-t.from[0])*f,t.from[1]+(t.e.pos[1]-t.from[1])*f];
  }
  private paint(t:Track,p:number) {
    return p===0 || p===1 ? (palettes[t.e.side]?.[p] ?? rockPalette[p]) : rockPalette[p];
  }
  private repaint(now:number, alloc:boolean) {
    if(alloc) {this.used=[0,0,0];this.padUsed=0;this.indicUsed=0;}
    let active=false, wrote=alloc;
    for(const t of this.tracks.values()){
      const e=t.e, node=isNode(e.kind), base=buildings.has(e.kind);
      const moving=!this.paused && t.start+t.duration > now;
      const working=!this.paused && (Boolean(e.hit) || (e.kind==="worker" && e.order!=="Свободен") || (base && (e.progress<1 || e.queue.length>0)));
      const was=t.at;
      t.at=this.location(t,now);
      active ||= moving || working;
      if(!alloc && !moving && !working && was[0]===t.at[0] && was[1]===t.at[1]) continue;
      wrote=true;
      const [x,z]=t.at;
      if(alloc) {
        const [[left,north],[right,south]]=this.drawBounds;
        const [ex,ez]=e.pos;
        t.first[0]=-1;
        if(Math.max(x,ex)<left-2 || Math.min(x,ex)>right+2 || Math.max(z,ez)<north-2 || Math.min(z,ez)>south+2)continue;
      } else if(t.first[0]===-1)continue;
      const phase=now*.008+e.id;
      const hit=e.hit && !this.paused ? .12*Math.max(0,Math.sin(phase*1.65)) : 0;
      const tx=hit&&e.hit ? Math.sign(e.hit[0]-x)*hit : 0;
      const tz=hit&&e.hit ? Math.sign(e.hit[1]-z)*hit : 0;
      const bob=moving ? .028+.025*Math.sin(phase*1.6) : working&&!base ? .018+.018*Math.sin(phase) : 0;
      const yaw=node||base?0:t.yaw;
      const cs=Math.cos(yaw), sn=Math.sin(yaw);
      const built=base ? .22+.78*e.progress : 1;
      art[e.kind].forEach(([a,y,b,w,h,d,p=0,shape=0,angle=0],pi)=>{
        if(alloc) t.first[pi]=this.used[shape]++;
        this.draw(this.pieces[shape],t.first[pi],x+a*cs+b*sn+tx,y*built+bob,z+b*cs-a*sn+tz,w,h*built,d,this.paint(t,p),yaw+angle);
      });
      const selected=this.selected.has(e.id), faction=e.side>=0;
      if(alloc) { t.indicator=[]; t.indicator[0]=this.padUsed++; }
      this.draw(this.pads,t.indicator[0],x,.009,z,base?.93:.67,.012,base?.93:.67,selected?0xefffdf:this.shadowColor);
      let it=1;
      const indicator=(a:number,y:number,b:number,w:number,h:number,d:number,col:number,rot=0)=>{
        if(alloc) t.indicator[it]=this.indicUsed++;
        this.draw(this.indicators,t.indicator[it++],a,y,b,w,h,d,col,rot);
      };
      // Side insignia: one luminous stroke for Azure, two for Ember.
      if(faction){
        indicator(x-(e.side?.09:0),.035,z+.35,.065,.016,.15,this.paint(t,1),e.side?-.32:.32);
        if(e.side) indicator(x+.09,.035,z+.35,.065,.016,.15,this.paint(t,1),.32);
      }
      if(faction && (selected || e.hp<e.maxHp || e.progress<1)){
        const ratio=limit(e.progress<1?e.progress:e.hp/e.maxHp,0,1);
        const y=base?1.00:.65;
        indicator(x,y,z,.74,.055,.09,0x202c2e);
        indicator(x-.35+ratio*.35,y+.048,z,.70*ratio,.045,.080,e.progress<1?0xf9d384:ratio<.35?0xff735e:this.paint(t,1));
      }
      if(base&&e.progress<1){
        const color=working&&Math.sin(phase)>.15 ? 0xf2ce82:0x9e8d63;
        for(const a of [-.42,.42]) for(const b of [-.40,.40]) indicator(x+a,.27,z+b,.06,.54,.06,color);
      }
      if(e.cargo) indicator(x+.19,.28+bob,z+.12,.14,.14,.14,e.cargo.kind==="ore"?rockPalette[3]:rockPalette[4]);
    }
    if(wrote) {
      this.pieces.forEach((m,i)=>this.upload(m,this.used[i]));
      this.upload(this.pads,this.padUsed);this.upload(this.indicators,this.indicUsed);
      this.dirty=true;
    }
    this.animated=active;
  }
  select(ids:number[]):void {
    const s=new Set(ids);
    if(s.size===this.selected.size && [...s].every(id=>this.selected.has(id)))return;
    this.selected=s;
    this.repaint(performance.now(),true);
  }
  preview(kind:Building|null,pos:Point|null,valid:boolean):void {
    if(kind && pos){
      const color=valid?0x70efa9:0xef6c61;
      art[kind].forEach(([a,y,b,w,h,d],i)=>this.draw(this.ghost,i,pos[0]+a,y,pos[1]+b,w,h,d,color));
      this.upload(this.ghost,art[kind].length);
    }else this.ghost.count=0;
    this.dirty=true;
  }
  mark(pos:Point):void {this.markAt=pos;this.markStart=performance.now();}
  center(pos:Point):void {this.look=[...pos];this.view();}
  pan(dx:number,dy:number):void {this.center([this.look[0]+dx,this.look[1]+dy]);}
  zoom(factor:number):void {
    if(!Number.isFinite(factor)||factor<=0)return;
    this.scale=limit(this.scale/factor,3.8,Math.min(24,32*this.height/this.width));this.view();
  }
  bounds():[Point,Point] {
    const x=this.scale*this.width/this.height,y=this.scale/.8;
    return [[limit(this.look[0]-x,0,63),limit(this.look[1]-y,0,63)],
      [limit(this.look[0]+x,0,63),limit(this.look[1]+y,0,63)]];
  }
  private screen(x:number,y:number,z:number,r:DOMRect):Point {
    const p=new T.Vector3(x,y,z).project(this.camera);
    return [r.left+(p.x+1)*r.width/2,r.top+(1-p.y)*r.height/2];
  }
  pick(clientX:number,clientY:number):{pos:Point;id?:number}|null {
    const r=this.canvas.getBoundingClientRect();
    if(clientX<r.left||clientY<r.top||clientX>r.right||clientY>r.bottom)return null;
    const x=this.look[0]+(2*(clientX-r.left)/r.width-1)*this.scale*this.width/this.height;
    const z=this.look[1]+(2*(clientY-r.top)/r.height-1)*this.scale/.8;
    const pos:Point=[Math.round(x),Math.round(z)];
    let best=.31,id:number|undefined, found:Point|undefined;
    for(const t of this.tracks.values()){
      const size=buildings.has(t.e.kind)?.52:.24;
      const [a,b]=this.screen(t.at[0],size,t.at[1],r);
      const dist=Math.hypot(a-clientX,b-clientY)*2*this.scale/r.height;
      if(dist<best){best=dist;id=t.e.id;found=t.e.pos;}
    }
    if(found) return {pos:found,id};
    if(pos.some(v=>v<0||v>63)) return null;
    for(const t of this.tracks.values()) if(t.e.pos[0]===pos[0] && t.e.pos[1]===pos[1]) return {pos,id:t.e.id};
    return {pos};
  }
  box(x1:number,y1:number,x2:number,y2:number):number[] {
    const r=this.canvas.getBoundingClientRect();
    return [...this.tracks.values()].filter(t=>{
      if(t.e.side!==0||isNode(t.e.kind)||buildings.has(t.e.kind))return false;
      const [x,y]=this.screen(t.at[0],.25,t.at[1],r);
      return x>=Math.min(x1,x2)&&x<=Math.max(x1,x2)&&y>=Math.min(y1,y2)&&y<=Math.max(y1,y2);
    }).map(t=>t.e.id);
  }
  private frame=(now:number)=>{
    if(this.dead)return;
    if(this.groundDirty){this.ground();this.repaint(now,true);}
    else if(this.animated) this.repaint(now,false);
    if(this.markAt){
      const p=(now-this.markStart)/650;
      if(p>=1){this.markAt=null;this.marker.count=0;}
      else if(p>=0){
        this.draw(this.marker,0,this.markAt[0],.025,this.markAt[1],.40+1.15*p,1,.40+1.15*p,this.c.setHex(0xc4f9d5).lerp(new T.Color(0x52766a),p));
        this.upload(this.marker,1);
      }
      this.dirty=true;
    }
    if(this.dirty){this.renderer.render(this.scene,this.camera);this.dirty=false;}
    this.raf=requestAnimationFrame(this.frame);
  };
  destroy():void {
    this.dead=true;cancelAnimationFrame(this.raf);this.observer.disconnect();
    this.scene.traverse(o=>{if(o instanceof T.InstancedMesh)o.dispose();});
    this.geometries.forEach(o=>o.dispose());this.materials.forEach(o=>o.dispose());this.groundTexture.dispose();this.renderer.dispose();
  }
}
