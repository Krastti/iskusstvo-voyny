import * as T from "three";
import { VoxelBatch } from "./voxel";
type Batch = T.InstancedMesh | VoxelBatch;
import type { Building, Entity, Kind, Point, State } from "./types";

type Part = [x:number, y:number, z:number, w:number, h:number, d:number, paint?:number, shape?:number, yaw?:number];
// Paints: 0 faction, 1 pale, 2 armour, 3 warm ore, 4 lavender crystal.
const art: Record<Kind, Part[]> = {
  hq: [[0,.09,0,.91,.17,.91,2],[0,.32,0,.76,.36,.67],[0,.54,-.055,.61,.20,.55,1],[0,.70,-.09,.42,.14,.42],[0,.79,-.08,.24,.08,.23,1],
       [0,.068,.36,.41,.13,.24,1],[0,.14,.31,.36,.11,.21,2],[0,.28,.35,.27,.25,.04,2],[-.31,.42,.25,.10,.46,.13,2],[.31,.42,.25,.10,.46,.13,2],
       [.15,.92,-.13,.038,.43,.038,1],[.28,1.04,-.13,.23,.139,.028],[.28,1.044,-.111,.055,.055,.014,1,0,Math.PI/4]],
  depot: [[0,.10,0,.81,.19,.81,2],[-.20,.31,0,.34,.41,.62],[.20,.30,0,.34,.38,.62],[-.2,.53,0,.32,.05,.62,1],[.2,.50,0,.32,.05,.62,1],[0,.23,.34,.38,.07,.07,2]],
  house: [[0,.07,0,.76,.14,.66,2],[0,.26,0,.61,.29,.49],[0,.45,0,.74,.18,.59,1,2,Math.PI/4],[0,.23,.26,.17,.14,.03,2]],
  factory: [[0,.10,0,.89,.17,.84,2],[0,.33,-.12,.73,.41,.52],[0,.33,.16,.50,.31,.22,2],[0,.16,.37,.45,.10,.27,1],[-.25,.64,-.25,.15,.28,.14,2],[-.25,.79,-.25,.15,.06,.14,1],[.22,.55,-.24,.21,.08,.2,1]],
  lab: [[0,.09,0,.79,.18,.75,2],[0,.32,0,.62,.31,.63],[0,.58,0,.50,.38,.50,1,1],[0,.53,0,.54,.10,.54,4,1],[-.28,.32,.20,.11,.26,.11,2],[.28,.32,.20,.11,.26,.11,2]],
  worker: [[0,.20,0,.33,.23,.29],[-.16,.075,0,.13,.14,.30,2],[.16,.075,0,.13,.14,.30,2],
           [0,.34,-.03,.185,.135,.18,1],[0,.255,.18,.23,.22,.11,3],[0,.32,.249,.090,.035,.02,2],
           [.235,.19,-.04,.05,.22,.058,3],[.23,.29,-.10,.12,.046,.16,3]],
  scout: [[0,.18,0,.36,.19,.46,0,2],[0,.29,-.06,.15,.15,.17,1],[-.21,.17,.06,.20,.07,.23,2],[.21,.17,.06,.20,.07,.23,2]],
  guard: [[0,.23,0,.45,.34,.36],[0,.45,-.03,.21,.16,.22,1],[0,.46,-.146,.146,.039,.037,2],
          [-.27,.35,0,.20,.21,.36,2],[.27,.35,0,.20,.21,.36,2],[-.27,.438,0,.16,.045,.30,1],[.27,.438,0,.16,.045,.30,1],
          [-.25,.25,-.22,.33,.36,.08],[-.25,.28,-.266,.175,.175,.026,1,0,Math.PI/4],[-.16,.08,.025,.17,.14,.36,2],[.16,.08,.025,.17,.14,.36,2]],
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
const palettes = [[0x26ccb1,0xc0fff0],[0xf47d42,0xffddb4],[0x539dff,0xd9edff],[0xe564b7,0xffd5ec]];
const SQ2=Math.sqrt(2), SQ6=Math.sqrt(6);
const START_SCALE=7.8;
const rockPalette = [0x829694,0x566663,0x364b48,0xffce62,0xc0a1ff];

type Track = { e: Entity; from:Point; start:number; duration:number; at:Point; yaw:number; first:number[]; indicator:number[]; };
export class Battlefield {
  private scene = new T.Scene();
  private camera = new T.OrthographicCamera();
  private renderer:T.WebGLRenderer;
  private observer:ResizeObserver;
  private raf=0;
  private dead=false;
  private look:Point=[9,32];
  private scale=START_SCALE;
  private size=64;
  private homes:Point[]=[];
  private seed=0;
  private width=1;
  private height=1;
  private match="";
  private paused=false;
  private tracks = new Map<number,Track>();
  private selected = new Set<number>();
  private walls = new Set<number>();
  private fog="";
  private paintedFog="";
  private groundPixels=new Uint8Array(64*64*4);
  private groundTexture=new T.DataTexture(this.groundPixels,64,64);
  private groundDirty=true;
  private tilesDirty=true;
  private floor:T.Mesh<T.PlaneGeometry,T.MeshBasicMaterial>;
  private skirt:T.Mesh;
  private cover:Batch;
  private drawBounds:[Point,Point]=[[0,0],[63,63]];
  private software=false;
  private rocks:Batch;
  private pieces:Batch[];
  private pads:Batch;
  private indicators:Batch;
  private ghost:Batch;
  private marker:Batch;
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
    this.renderer.setClearColor(0x101d29);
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
    const hemi=new T.HemisphereLight(0xe4f4ff,0x657584,1.67);
    const sun=new T.DirectionalLight(0xffedc4,1.85);
    sun.position.set(-12,23,9);
    this.scene.add(hemi,sun);
    const mesh=(g:T.BufferGeometry,m:T.Material,n:number):Batch => {
      if(this.software && g === box) {
        const batch = new VoxelBatch(n, m === lit);
        this.scene.add(batch);
        this.geometries.push(batch.geometry);
        this.materials.push(batch.material);
        return batch;
      }
      const o=new T.InstancedMesh(g,m,n);
      o.instanceMatrix.setUsage(T.DynamicDrawUsage);
      o.frustumCulled=false;
      o.count=0;
      this.scene.add(o);
      return o;
    };
    this.groundTexture.colorSpace=T.SRGBColorSpace;
    const floorGeometry=new T.PlaneGeometry(1,1).rotateX(-Math.PI/2);
    // Plane UVs run north to south opposite the map array.
    const textureUV=floorGeometry.attributes.uv;
    for(let i=0;i<textureUV.count;i++) textureUV.setY(i,1-textureUV.getY(i));
    const floorMaterial=new T.MeshBasicMaterial({map:this.groundTexture});
    floorMaterial.onBeforeCompile=shader=>{
      shader.fragmentShader=shader.fragmentShader.replace("#include <map_fragment>", `
        #include <map_fragment>
        vec2 uvCells = vMapUv * vec2(textureSize(map, 0));
        vec2 cell = fract(uvCells);
        vec2 edge = min(cell, 1.0 - cell);
        float line = 1.0 - smoothstep(0.0, max(0.038, length(fwidth(uvCells)) * 0.55), min(edge.x, edge.y));
        float revealGrid = 1.0 - smoothstep(0.17, 0.36, length(fwidth(uvCells)));
        diffuseColor.rgb *= 1.0 - line * revealGrid * 0.135;
        float grain = fract(sin(dot(floor(uvCells * 13.0), vec2(23.37, 91.953))) * 18753.39);
        diffuseColor.rgb *= 1.0 + (grain - 0.5) * 0.07 * revealGrid;
      `);
    };
    this.geometries.push(floorGeometry);this.materials.push(floorMaterial);
    this.floor=new T.Mesh(floorGeometry,floorMaterial);
    this.scene.add(this.floor);
    const side=new T.MeshLambertMaterial({color:0x39464d});
    this.materials.push(side);
    this.skirt=new T.Mesh(box,side);
    this.scene.add(this.skirt);
    this.setBoard(64);
    this.rocks=mesh(box,lit,8192);
    this.cover=mesh(box,lit,4096);
    const cap=8192;
    this.pieces=[mesh(box,lit,cap),mesh(jewel,lit,cap),mesh(wedge,lit,cap)];
    // Tiny software-rendered shadows join the same face batches as the voxels.
    this.pads=mesh(this.software ? box : disc,flat,4096);
    this.indicators=mesh(box,flat,12288);
    this.ghost=mesh(box,lit,20);
    this.marker=mesh(rim,flat,1);
    this.observer=new ResizeObserver(()=>this.resize());
    this.observer.observe(canvas);
    this.resize();
    this.ground();
    this.raf=requestAnimationFrame(this.frame);
  }
  private draw(o:Batch,i:number,x:number,h:number,z:number,w:number,v:number,d:number, color:number|T.Color, yaw=0) {
    if(o instanceof VoxelBatch){
      o.box(i,x,h,z,w,v,d,typeof color === "number" ? this.c.setHex(color) : color,yaw);
      return;
    }
    this.tr.position.set(x,h,z);
    this.tr.scale.set(w,v,d);
    this.tr.rotation.y=yaw;
    this.tr.updateMatrix();
    o.setMatrixAt(i,this.tr.matrix);
    o.setColorAt(i,typeof color === "number" ? this.c.setHex(color) : color);
  }
  private upload(o:Batch, count:number) {
    if(o instanceof VoxelBatch){o.upload(count);return;}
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
  private setBoard(n:number) {
    this.size=n;
    this.paintedFog="";
    this.groundTexture.dispose();
    this.groundPixels=new Uint8Array(n*n*4);
    this.groundTexture=new T.DataTexture(this.groundPixels,n,n);
    this.groundTexture.colorSpace=T.SRGBColorSpace;
    this.floor.material.map=this.groundTexture;
    this.floor.position.set((n-1)/2,-.01,(n-1)/2);
    this.floor.scale.set(n,1,n);
    this.skirt.position.set((n-1)/2,-.46,(n-1)/2);
    this.skirt.scale.set(n,.85,n);
    this.tilesDirty=true;
  }
  private view() {
    const halfY=this.scale, halfX=halfY*this.width/this.height;
    this.camera.left=-halfX; this.camera.right=halfX;
    this.camera.top=halfY; this.camera.bottom=-halfY;
    this.camera.near=.1; this.camera.far=220;
    this.camera.position.set(this.look[0]+64,64,this.look[1]+64);
    this.camera.lookAt(this.look[0],0,this.look[1]);
    this.camera.updateProjectionMatrix(); this.camera.updateMatrixWorld();
    this.drawBounds=this.bounds();
    this.groundDirty=true;
    this.dirty=true;
  }
  private terrain(x:number,z:number) {
    // Broad ribbons and mottled patches are paint, never hidden obstacles.
    const biome=Math.sin((x+this.seed%97)*.173+Math.cos(z*.123)*2.1)+Math.cos((z+this.seed%43)*.146-x*.046);
    const track=Math.abs(Math.sin(x*.087-z*.113+Math.sin(z*.17)*.43))<.12;
    const home=this.homes.find(([a,b])=>Math.max(Math.abs(x-a),Math.abs(z-b))<=3);
    const square=home ? Math.max(Math.abs(x-home[0]),Math.abs(z-home[1])) : 4;
    const axial=home ? x===home[0] || z===home[1] : false;
    return {biome,track,court:square<=2,plazaEdge:square===3,axial};
  }
  private ground() {
    const t=new T.Color(), f=new T.Color(), n=this.size;
    if(this.tilesDirty){
      for(let i=0;i<n*n;i++){
        // Geometry is immutable during a match: only repaint tiles whose fog changed.
        if(this.paintedFog.length && this.paintedFog[i]===this.fog[i])continue;
        const x=i%n,z=Math.floor(i/n),v=this.fog[i] ?? "0";
        const roll=hash(i+1+this.seed);
        if(v==="0") t.setHex(0x172b3b).multiplyScalar(.92+roll*.13);
        else {
          const {biome,track,court,plazaEdge,axial}=this.terrain(x,z);
          t.setHex(this.walls.has(i) ? 0x746e60 : 0x4f7865);
          t.lerp(f.setHex(0x91a36c),limit(.31+biome*.125+roll*.14,0,1));
          if(track||court) t.lerp(f.setHex(0xb7aa86),court?.55:.35);
          if(court && (x+z)%2===0) t.multiplyScalar(1.11);
          if(axial && (court || plazaEdge)) t.lerp(f.setHex(0xc5c4a4),.25);
          if(plazaEdge && !axial) t.lerp(f.setHex(0x59645f),.27);
          if(v==="1") t.multiplyScalar(.47).lerp(f.setHex(0x263e50),.15);
        }
        t.convertLinearToSRGB();
        const p=i*4;
        this.groundPixels[p]=Math.round(limit(t.r,0,1)*255);
        this.groundPixels[p+1]=Math.round(limit(t.g,0,1)*255);
        this.groundPixels[p+2]=Math.round(limit(t.b,0,1)*255);
        this.groundPixels[p+3]=255;
      }
      this.paintedFog=this.fog;
      this.groundTexture.needsUpdate=true;
      this.tilesDirty=false;
    }
    let rocks=0,cover=0;
    const [[left,north],[right,south]]=this.drawBounds;
    const edgeX=(this.scale*this.width/this.height+1.6)*SQ2;
    const edgeY=(this.scale+1.8)*SQ6;
    for(let z=Math.max(0,Math.floor(north)-3);z<=Math.min(n-1,Math.ceil(south)+3);z++){
      for(let x=Math.max(0,Math.floor(left)-3);x<=Math.min(n-1,Math.ceil(right)+3);x++){
        const dx=x-this.look[0],dz=z-this.look[1];
        if(Math.abs(dx-dz)>edgeX||Math.abs(dx+dz)>edgeY)continue;
        const i=z*n+x,v=this.fog[i];
        if(!v || v==="0")continue;
        const roll=hash(i+1+this.seed), dim=v==="1"?.49:1;
        if(this.walls.has(i)){
          if(rocks+2>=8192)continue;
          const h=.31+.40*roll;
          t.setHex(0x7d8170).multiplyScalar(dim);
          this.draw(this.rocks,rocks++,x,h*.5,z,.98,h,.98,t);
          if(this.scale<23 && roll>.34){
            t.setHex(0xa2a28a).multiplyScalar(dim);
            this.draw(this.rocks,rocks++,x-.095,h+.09,z+.075,.79,.18+roll*.12,.72,t);
          }
          // Cliff pines occupy only blocked cells, below the silhouette of nearby HQs.
          const verge=x>0 && !this.walls.has(i-1) || x<n-1 && !this.walls.has(i+1) || z>0 && !this.walls.has(i-n) || z<n-1 && !this.walls.has(i+n);
          if(this.scale<15 && verge && cover+4<4096 && hash(i*73+17)>.56){
            const ox=x-.23,oz=z+.04,foot=h+(roll>.34?.19:0);
            t.setHex(0x77583e).multiplyScalar(dim);
            this.draw(this.cover,cover++,ox,foot+.09,oz,.074,.23,.079,t);
            t.setHex(0x285e50).multiplyScalar(dim);
            this.draw(this.cover,cover++,ox,foot+.18,oz,.34,.16,.34,t,Math.PI/6);
            t.setHex(0x427b5f).multiplyScalar(dim);
            this.draw(this.cover,cover++,ox,foot+.30,oz,.23,.139,.23,t,Math.PI/6);
            t.setHex(0x689870).multiplyScalar(dim);
            this.draw(this.cover,cover++,ox,foot+.39,oz,.13,.099,.13,t,Math.PI/6);
          }
        }else if(this.scale<18 && roll>.82 && cover+3<4096){
          const {biome,track,court}=this.terrain(x,z);
          if(track||court)continue;
          // Low edge tufts stay below units and leave the centre of every cell open.
          const a=hash(i*31)> .5 ? -.35:.35,b=hash(i*11)>.5?-.31:.31;
          t.setHex(biome>1.16?0xa9a272:0x7eaa77).multiplyScalar(dim);
          this.draw(this.cover,cover++,x+a,.043,z+b,.11,.086,.14,t);
          this.draw(this.cover,cover++,x+a*.74,.08,z+b*.88,.055,.16,.066,t);
          if(roll>.94) {
            t.setHex(0xd0c18f).multiplyScalar(dim);
            this.draw(this.cover,cover++,x+a*.74,.166,z+b*.88,.075,.035,.075,t);
          }
        }
      }
    }
    this.groundDirty=false;
    this.upload(this.rocks,rocks);
    this.upload(this.cover,cover);
    this.dirty=true;
  }
  update(s:State):void {
    const now=performance.now();
    const changed=this.match!==s.match;
    this.paused=s.paused;
    if(changed){
      this.match=s.match; this.tracks.clear(); this.selected.clear(); this.markAt=null;
      this.homes=s.homes ?? [[9,32]];
      this.seed=s.options.seed|0;
      this.setBoard(s.size || 64);
      this.look=[...(this.homes[0] ?? [9,32])];
      this.scale=START_SCALE;
      this.view();
    }
    if(changed)this.walls=new Set(s.walls);
    if(changed || s.fog!==this.fog){
      this.fog=s.fog; this.tilesDirty=true; this.ground();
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

      if(!alloc && !moving && !working && was[0]===t.at[0] && was[1]===t.at[1]) continue;
      wrote=true;
      const [x,z]=t.at;
      if(alloc) {
        const [[left,north],[right,south]]=this.drawBounds;
        const [ex,ez]=e.pos;
        t.first[0]=-1;
        if(Math.max(x,ex)<left-2 || Math.min(x,ex)>right+2 || Math.max(z,ez)<north-2 || Math.min(z,ez)>south+2)continue;
      } else if(t.first[0]===-1)continue;
      active ||= moving || working;
      const phase=now*.008+e.id;
      const hit=e.hit && !this.paused ? .12*Math.max(0,Math.sin(phase*1.65)) : 0;
      const tx=hit&&e.hit ? Math.sign(e.hit[0]-x)*hit : 0;
      const tz=hit&&e.hit ? Math.sign(e.hit[1]-z)*hit : 0;
      const bob=moving ? .028+.025*Math.sin(phase*1.6) : working&&!base ? .018+.018*Math.sin(phase) : 0;
      const yaw=node||base?0:t.yaw;
      const cs=Math.cos(yaw), sn=Math.sin(yaw);
      const built=base ? .22+.78*e.progress : 1;
      art[e.kind].forEach(([a,y,b,w,h,d,p=0,shape=0,angle=0],pi)=>{
        if(alloc) t.first[pi]=this.used[shape]<8192 ? this.used[shape]++ : -1;
        if(t.first[pi]<0)return;
        this.draw(this.pieces[shape],t.first[pi],x+a*cs+b*sn+tx,y*built+bob,z+b*cs-a*sn+tz,w,h*built,d,this.paint(t,p),yaw+angle);
      });
      const selected=this.selected.has(e.id), faction=e.side>=0;
      if(alloc) { t.indicator=[]; t.indicator[0]=this.padUsed<4096?this.padUsed++:-1; }
      const pad=(selected?1:base?.93:.67)*(this.software?.87:1);
      if(t.indicator[0]>=0) this.draw(this.pads,t.indicator[0],x,.009,z,pad,.012,pad,selected?0xeaffd1:this.shadowColor);
      let it=1;
      const indicator=(a:number,y:number,b:number,w:number,h:number,d:number,col:number,rot=0)=>{
        if(alloc) t.indicator[it]=this.indicUsed<12288?this.indicUsed++:-1;
        const index=t.indicator[it++];
        if(index>=0)this.draw(this.indicators,index,a,y,b,w,h,d,col,rot);
      };
      // Four preattentive glyphs: allied pair share a single/repeated motif.
      if(faction){
        const glyph=e.side>=2 ? 2 : 1;
        const diamond=e.side%2===0;
        const tileX=x+.33,tileZ=z+.32,col=this.paint(t,1);
        indicator(tileX,.025,tileZ,.29,.024,.20,0x242f38);
        for(let g=0;g<glyph;g++){
          const a=tileX+(g-(glyph-1)/2)*.116;
          indicator(a,.043,tileZ,diamond?.075:.125,.016,diamond?.075:.039,col,diamond?Math.PI/4:-.40);
        }
      }
      if(selected){
        const k=base?.50:.43;
        for(const [a,b] of [[k,0],[-k,0],[0,k],[0,-k]]){
          indicator(x+a,.035,z+b,a?.035:.28,.022,b?.035:.28,0xc6ff83);
        }
      }
      if(faction && (selected || e.hp<e.maxHp || e.progress<1)){
        const ratio=limit(e.progress<1?e.progress:e.hp/e.maxHp,0,1);
        const y=base?1.00:.65;
        // The bar follows the screen horizontal rather than the diagonal tile grid.
        const shift=(ratio-1)*.35/SQ2;
        indicator(x,y,z,.74,.048,.12,0x202c2e,Math.PI/4);
        indicator(x+shift,y+.031,z-shift,.70*ratio,.032,.082,e.progress<1?0xf9d384:ratio<.35?0xff735e:this.paint(t,1),Math.PI/4);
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
    }else this.upload(this.ghost,0);
    this.dirty=true;
  }
  mark(pos:Point):void {this.markAt=pos;this.markStart=performance.now();}
  center(pos:Point):void {
    this.look=[limit(pos[0],0,this.size-1),limit(pos[1],0,this.size-1)];
    this.view();
  }
  private fromView(right:number,down:number):Point {
    const x=right/SQ2, d=down*SQ6/2;
    return [this.look[0]+x+d,this.look[1]-x+d];
  }
  pan(dx:number,dy:number):void {this.center(this.fromView(dx,dy));}
  zoom(factor:number):void {
    if(!Number.isFinite(factor)||factor<=0)return;
    this.scale=limit(this.scale/factor,3.8,Math.min(38,this.size*.39));this.view();
  }
  corners():Point[] {
    const h=this.scale,w=h*this.width/this.height;
    return [this.fromView(-w,-h),this.fromView(w,-h),this.fromView(w,h),this.fromView(-w,h)];
  }
  bounds():[Point,Point] {
    const p=this.corners(), max=this.size-1;
    const xs=p.map(q=>q[0]), zs=p.map(q=>q[1]);
    return [[limit(Math.min(...xs),0,max),limit(Math.min(...zs),0,max)],
      [limit(Math.max(...xs),0,max),limit(Math.max(...zs),0,max)]];
  }
  private screen(x:number,y:number,z:number,r:DOMRect):Point {
    const p=new T.Vector3(x,y,z).project(this.camera);
    return [r.left+(p.x+1)*r.width/2,r.top+(1-p.y)*r.height/2];
  }
  pick(clientX:number,clientY:number):{pos:Point;id?:number}|null {
    const r=this.canvas.getBoundingClientRect();
    if(clientX<r.left||clientY<r.top||clientX>r.right||clientY>r.bottom)return null;
    const scale=2*this.scale/r.height;
    const [x,z]=this.fromView((clientX-r.left-r.width/2)*scale,(clientY-r.top-r.height/2)*scale);
    const pos:Point=[Math.round(x),Math.round(z)];
    let best=.31,id:number|undefined, found:Point|undefined;
    for(const t of this.tracks.values()){
      const size=buildings.has(t.e.kind)?.52:.24;
      const [a,b]=this.screen(t.at[0],size,t.at[1],r);
      const dist=Math.hypot(a-clientX,b-clientY)*2*this.scale/r.height;
      if(dist<best){best=dist;id=t.e.id;found=t.e.pos;}
    }
    if(found) return {pos:found,id};
    if(pos.some(v=>v<0||v>=this.size)) return null;
    for(const t of this.tracks.values()) if(t.e.pos[0]===pos[0] && t.e.pos[1]===pos[1]) return {pos,id:t.e.id};
    return {pos};
  }
  box(x1:number,y1:number,x2:number,y2:number):number[] {
    const r=this.canvas.getBoundingClientRect();
    return [...this.tracks.values()].filter(t=>{
      if(isNode(t.e.kind)||buildings.has(t.e.kind))return false;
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
