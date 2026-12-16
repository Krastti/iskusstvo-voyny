import * as T from "three";
import { airframes } from "./flights";
import { shipPose } from "./ships";
import { actions } from "./action-art";
import { activeBases, attackPose, clockTick, requiresMark, works } from "./board";
import { canopy, meadow, Wildlife, type Paint } from "./nature";
import { VoxelBatch } from "./voxel";
type Batch = T.InstancedMesh | VoxelBatch;
import type { Building, Entity, Kind, Point, Resource, State } from "./types";

type Part = [x:number, y:number, z:number, w:number, h:number, d:number, paint?:number, shape?:number, yaw?:number];
// Paints: 0 faction, 1 pale, 2 armour, 3 warm ore, 4 lavender crystal.
const shaft = (paint:number):Part[] => [[0,.06,0,.98,.12,.98,2],[0,.28,-.19,.88,.36,.52,2],
    [0,.48,-.22,.64,.19,.40,2],[0,.64,-.25,.41,.13,.29,1],[0,.31,.05,.44,.38,.09,21],
    ...[-.27,.27].map((x):Part=>[x,.34,.11,.11,.47,.12,9]),
    [0,.58,.11,.79,.12,.18],[0,.58,.21,.10,.08,.04,22],
    ...[-.125,.125].map((x):Part=>[x,.13,.29,.04,.05,.40,1]),
    [0,.235,.35,.32,.14,.21],[0,.33,.35,.23,.08,.16,paint],[0,.78,-.25,.25,.16,.19,paint,0,.785]];
const art: Record<Kind, Part[]> = {
  hq: [[0,.09,0,.91,.17,.91,2],[0,.32,0,.76,.36,.67],[0,.54,-.055,.61,.20,.55,1],[0,.70,-.09,.42,.14,.42],[0,.79,-.08,.24,.08,.23,1],
       [0,.068,.36,.41,.13,.24,1],[0,.14,.31,.36,.11,.21,2],[0,.28,.35,.27,.25,.04,2],[-.31,.42,.25,.10,.46,.13,2],[.31,.42,.25,.10,.46,.13,2],
       [.15,.92,-.13,.038,.43,.038,1],[.28,1.04,-.13,.23,.139,.028],[.28,1.044,-.111,.055,.055,.014,1,0,Math.PI/4]],
  depot: [[0,.10,0,.81,.19,.81,2],[-.20,.31,0,.34,.41,.62],[.20,.30,0,.34,.38,.62],[-.2,.53,0,.32,.05,.62,1],[.2,.50,0,.32,.05,.62,1],[0,.23,.34,.38,.07,.07,2]],
  house: [[0,.07,0,.76,.14,.66,2],[0,.26,0,.61,.29,.49],[0,.45,0,.74,.18,.59,1,2,Math.PI/4],[0,.23,.26,.17,.14,.03,2]],
  factory: [[0,.10,0,.89,.17,.84,2],[0,.33,-.12,.73,.41,.52],[0,.33,.16,.50,.31,.22,2],[0,.16,.37,.45,.10,.27,1],[-.25,.64,-.25,.15,.28,.14,2],[-.25,.79,-.25,.15,.06,.14,1],[.22,.55,-.24,.21,.08,.2,1]],
  lab: [[0,.09,0,.79,.18,.75,2],[0,.32,0,.62,.31,.63],[0,.58,0,.50,.38,.50,1,1],[0,.53,0,.54,.10,.54,4,1],[-.28,.32,.20,.11,.26,.11,2],[.28,.32,.20,.11,.26,.11,2]],
  academy: [[0,.08,0,.98,.15,.96,2],[0,.35,-.10,.83,.44,.60],[0,.19,.25,.83,.10,.41,1],
    ...[-.31,-.1,.1,.31].map((x):Part=>[x,.42,.29,.09,.43,.09,1]),
    [0,.67,0,.95,.12,.87,2],[0,.77,0,.86,.10,.74,1],[0,.86,0,.64,.08,.53],[0,.97,0,.25,.22,.25,4,1]],
  well: [[0,.09,0,.86,.17,.81,2],[-.21,.34,0,.25,.45,.52],[.19,.25,0,.34,.31,.32,21],
    [.19,.4,0,.37,.11,.34,22],[-.23,.77,0,.13,.50,.13,2],[-.2,.98,0,.70,.14,.15,3],
    [.1,.79,0,.05,.33,.06,1],[.1,.64,0,.16,.12,.15]],
  station: [[0,.14,0,.72,.28,.66,2],[0,.39,0,.58,.22,.56],[0,.66,0,.13,.47,.13,1],
    [0,.85,0,.52,.08,.48,2],[0,.96,0,.24,.14,.22],[.2,.98,0,.12,.07,.07,22],[-.2,.98,0,.12,.07,.07,22],
    [0,1.08,0,.79,.035,.075,1],[0,1.08,0,.075,.035,.79,1]],
  airfield: [[0,.07,0,.99,.14,.99,2],[0,.15,0,.89,.06,.89],[-.18,.19,0,.09,.03,.59,1],
    [.18,.19,0,.09,.03,.59,1],[0,.19,0,.35,.03,.085,1],[-.40,.41,-.35,.17,.59,.22,2],
    [-.4,.74,-.35,.26,.17,.29,22],[-.4,.86,-.35,.29,.07,.31,1]],
  silo: [[0,.09,0,.95,.18,.90,2],[0,.29,0,.81,.24,.78],[0,.5,0,.74,.18,.70,2],
    [0,.66,0,.54,.16,.51,1],[0,.78,0,.35,.09,.32,3],[0,.41,.38,.32,.23,.06,21]],
  mine: shaft(3),
  goldmine: shaft(11),
  crystalmine: shaft(4),
  sawmill: [[0,.09,0,.96,.18,.94,9],[0,.26,-.17,.71,.22,.52,10],
    ...[-.3,.3].map((x):Part=>[x,.47,-.15,.09,.63,.1,9]),
    [0,.82,-.17,.93,.12,.58],[0,.45,.05,.27,.25,.08,1,0,.785],
    ...[.2,.36].map((z):Part=>[0,.25,z,.83,.14,.13,10]),[0,.38,.28,.8,.14,.13,9]],
  yard: [[0,.09,0,1.04,.18,1.04,9], [0,.16,.34,.92,.13,.25,10],
    ...[-.39,.39].map((x):Part=>[x,.6,-.32,.095,1.11,.095,2]),
    [0,1.11,-.32,.9,.13,.12],[.2,.9,-.32,.05,.33,.06,3],
    [-.25,.25,.21,.35,.27,.25,10],[.26,.24,.14,.29,.21,.4,9]],
  barracks: [[0,.08,0,.99,.16,.93,2],[0,.32,0,.88,.42,.67],[0,.58,0,.94,.18,.77,1,2,Math.PI/4],
    [-.24,.34,.35,.17,.12,.04,22],[.24,.34,.35,.17,.12,.04,22],[0,.28,.37,.21,.34,.1,2],
    [.34,.65,-.32,.06,.33,.06,2],[.44,.78,-.32,.22,.10,.045]],
  tower: [[0,.07,0,.84,.14,.84,2],
    ...[-.25,.25].flatMap(a=>[-.25,.25].map((b):Part=>[a,.57,b,.11,1.08,.11,9])),
    [0,.68,0,.62,.06,.62,10],[0,1.10,0,.79,.13,.79],
    [0,1.26,0,.63,.24,.64,2],[0,1.44,0,.85,.16,.81,1],
    [0,1.28,.34,.30,.13,.07,12], [.34,1.28,0,.07,.13,.30,12]],
  platform: [[0,.09,0,.98,.18,.98,2],[0,.25,0,.82,.22,.78],
    [0,.45,0,.6,.23,.55,2],[0,.60,0,.56,.11,.53,1],
    [-.31,.53,0,.12,.43,.48],[.31,.53,0,.12,.43,.48],
    [0,.71,0,.3,.17,.3,22,0,.785],[0,.87,0,.17,.14,.17,1,0,.785]],
  port: [[0,.09,0,.99,.18,.99,9],[0,.17,0,.92,.08,.92,10],
    [-.25,.40,-.19,.39,.39,.38],[-.25,.64,-.19,.48,.14,.46,1],
    [.28,.58,.08,.11,.84,.11,2],[.12,.98,.08,.44,.10,.10,3],
    [-.08,.87,.08,.045,.24,.05,2],[0,.23,.38,.16,.15,.13,1]],
  oil: [[0,.055,0,.93,.1,.90,10],[.02,.12,-.03,.82,.055,.73,21],[.07,.15,.01,.55,.026,.55,2],
    [.12,.18,.05,.40,.03,.21,21],[-.13,.205,-.13,.25,.035,.08,22],[-.22,.39,.2,.16,.40,.17,21],
    [-.22,.62,.2,.09,.09,.09,22]],
  worker: [[0,.20,0,.33,.23,.29],[-.16,.075,0,.13,.14,.30,2],[.16,.075,0,.13,.14,.30,2],
           [0,.34,-.03,.185,.135,.18,1],[0,.255,.18,.23,.22,.11,3],[0,.32,.249,.090,.035,.02,2],
           [.235,.19,-.04,.05,.22,.058,3],[.23,.29,-.10,.12,.046,.16,3]],
  scout: [[0,.18,0,.36,.19,.46,0,2],[0,.29,-.06,.15,.15,.17,1],[-.21,.17,.06,.20,.07,.23,2],[.21,.17,.06,.20,.07,.23,2]],
  guard: [[0,.23,0,.45,.34,.36],[0,.45,-.03,.21,.16,.22,1],[0,.46,-.146,.146,.039,.037,2],
          [-.27,.35,0,.20,.21,.36,2],[.27,.35,0,.20,.21,.36,2],[-.27,.438,0,.16,.045,.30,1],[.27,.438,0,.16,.045,.30,1],
          [-.25,.25,-.22,.33,.36,.08],[-.25,.28,-.266,.175,.175,.026,1,0,Math.PI/4],[-.16,.08,.025,.17,.14,.36,2],[.16,.08,.025,.17,.14,.36,2]],
  runner: [[0,.20,0,.22,.21,.46],[-.16,.15,.06,.13,.14,.28],[.16,.15,.06,.13,.14,.28],[0,.34,-.13,.14,.12,.18,1]],
  medic: [[0,.26,0,.45,.23,.43],[0,.4,0,.16,.04,.34,1],[0,.4,0,.34,.04,.12,1],[-.17,.12,0,.12,.11,.32,2],[.17,.12,0,.12,.11,.32,2]],
  shooter: [[0,.22,0,.33,.41,.31],[0,.51,0,.28,.18,.28,1],[0,.61,0,.53,.065,.51,2],
            [0,.68,0,.29,.12,.31],[.19,.33,.05,.10,.10,.61,2],[.19,.33,.39,.11,.13,.12,3],
            [0,.32,-.18,.27,.25,.12,3]],
  warden: [[0,.32,0,.55,.44,.47],[0,.58,-.06,.36,.25,.35,2],[0,.63,-.07,.40,.10,.39],
    [0,.71,-.07,.12,.17,.22,4],[0,.55,-.24,.24,.055,.06,22],
    ...[-1,1].flatMap((i):Part[]=>[[i*.30,.47,0,.23,.27,.54,2],[i*.31,.57,0,.24,.11,.52],
      [i*.31,.64,0,.13,.051,.37,4],[i*.17,.12,0,.24,.21,.45,2]]),
    [-.16,.33,-.28,.45,.50,.10],[-.16,.33,-.35,.105,.36,.05,1],[-.16,.33,-.35,.28,.089,.045,1]],
  specter: [[0,.33,.06,.33,.48,.30],[0,.48,-.05,.29,.26,.27,2],[0,.57,-.03,.33,.12,.31],
    [0,.48,-.19,.25,.057,.032,22],[0,.36,-.13,.37,.09,.16,4],
    ...[-1,1].flatMap((i):Part[]=>[[i*.19,.22,.11,.10,.30,.34,2,0,i*.28],
      [i*.13,.09,-.02,.089,.16,.19,2],[i*.22,.38,.015,.11,.09,.22]]),
    [0,.29,.23,.18,.22,.17,4],[0,.19,.33,.11,.14,.12,22]],
  heavy: [[0,.20,0,.49,.25,.49],[-.24,.14,0,.17,.19,.57,2],[.24,.14,0,.17,.19,.57,2],[0,.39,0,.36,.24,.36],[0,.54,0,.21,.08,.21,1]],
  // Iron has silvery, flat seams; gold has warm faceted inclusions.
  ore: [[0,.105,0,.91,.20,.83,2],[-.18,.27,.12,.43,.30,.56,5],[.21,.34,-.13,.37,.45,.46,6],
        [.19,.59,-.13,.28,.064,.34,7],[-.18,.43,.15,.37,.06,.24,7],[.19,.33,.13,.34,.065,.09,7]],
  crystal: [[0,.09,0,.82,.16,.72,2],[-.05,.38,-.13,.32,.71,.30,4,1,.4],[-.22,.25,.15,.23,.46,.24,8,1,1],
            [.20,.30,.14,.24,.55,.24,4,1,.7],[.25,.17,-.21,.21,.33,.19,8,1,.35]],
  gold: [[0,.08,0,.87,.15,.82,9],[-.14,.20,-.13,.59,.22,.46,10],[.19,.2,.13,.39,.25,.46,9],
         [-.10,.40,-.12,.36,.33,.34,11,0,.34],[-.22,.2,.21,.25,.24,.25,3,0,.12],
         [.18,.36,.16,.26,.23,.26,3,0,-.3],[.08,.56,-.11,.16,.1,.18,12]],
  wood: [[0,.24,0,.18,.48,.18,9],[0,.44,0,.79,.27,.79,13],[0,.66,0,.65,.25,.65,14],
         [0,.87,0,.48,.24,.48,15],[0,1.05,0,.30,.17,.30,16],[0,1.18,0,.15,.13,.15,16]],
};
// Only resource trees have a sunny ribbon and a lime crown. Keep the
// stripe above the lowest bough, visible from both camera-facing sides.
const snowFir:Part[] = [[0,.24,0,.19,.48,.19,9],[0,.43,0,.79,.24,.79,27],
  [0,.55,0,.72,.084,.72,28],[0,.68,0,.56,.27,.56,27],[0,.81,0,.53,.09,.53,28],
  [0,.94,0,.34,.23,.34,27],[0,1.08,0,.26,.14,.26,29],[0,1.19,0,.13,.10,.13,29]];
const timberBand:Part[] = [[0,.27,0,.257,.117,.257,26],[.18,.68,.282,.12,.21,.135,26]];
const farSnow:Part[] = [[0,.38,0,.78,.69,.78,27],[0,.88,0,.48,.41,.48,29]];
const broadleaf:Part[] = [[0,.25,0,.19,.50,.19,9],[0,.45,0,.68,.27,.66,17],
    [-.15,.66,.07,.63,.36,.64,18],[.16,.65,-.08,.55,.45,.52,19],[.03,.86,.06,.56,.25,.53,20]];
const timber = [art.wood, broadleaf, snowFir].map(parts=>[...parts,...timberBand]);
const cactus:Part[] = [[0,.45,0,.19,.89,.21,23],[0,.92,0,.14,.09,.16,24],
  [-.17,.37,0,.34,.14,.13,23],[-.32,.52,0,.14,.39,.14,24],[.14,.55,.02,.28,.15,.15,23],
  [.26,.63,.02,.13,.29,.13,24],[-.32,.75,0,.1,.08,.1,25]];
const distantCactus:Part[] = [[0,.44,0,.22,.89,.22,23],[0,.47,0,.65,.19,.16,24]];
const farNodes:Record<Resource,Part[]> = {
  oil: [[0,.12,0,.90,.2,.85,21],[.06,.24,.10,.46,.05,.14,22]],
  ore: [[0,.19,0,.89,.38,.84,5],[.05,.43,0,.57,.13,.49,7]],
  gold: [[0,.12,0,.87,.24,.8,9],[0,.35,0,.62,.34,.57,11]],
  crystal: [[0,.28,0,.62,.58,.62,4,0,.44]],
  wood: [[0,.36,0,.76,.64,.76,14],[0,.86,0,.44,.41,.44,16]],
};
const buildings = new Set<Kind>(["hq","house","depot","lab","factory","academy","airfield","well","station","silo","yard","barracks","tower","port","platform",...works]);
const isNode = (k:Kind):k is Resource => k === "ore" || k === "crystal" || k === "wood" || k === "gold" || k === "oil";
const cargoPaint = {ore:7,crystal:4,wood:18,gold:11,oil:22};
const limit = (v:number,lo:number,hi:number) => lo>hi ? (lo+hi)/2 : Math.max(lo,Math.min(hi,v));
const hash = (i:number) => ((Math.imul(i ^ 0x78a54aa3,1597334677) >>> 9) % 4096) / 4096;
const palettes = [[0x26ccb1,0xc0fff0],[0xf47d42,0xffddb4],[0x539dff,0xd9edff],[0xe564b7,0xffd5ec],
  [0xdec1ff,0xf4ddff],[0xf8e983,0xfff2b5],[0x9cf078,0xc3ffad],[0xff8177,0xffc7ba]];
const SQ2=Math.sqrt(2), SQ6=Math.sqrt(6);
const START_SCALE=7.8;
const rockPalette = [0x829694,0x566663,0x364b48,0xffce62,0xc0a1ff,
  0x607a8d,0x7796a7,0xd3f5ff,0x945fc4,0x765034,0x9b6b3f,0xffbf22,0xfff1a9,
  0x173f36,0x22624b,0x338455,0x68ad60,0x375837,0x699e40,0x537c34,0xa0bf50,
  0x141627,0x68e9ff,0x23795c,0x68ad69,0xf57876,
  0xffc745,0x449a77,0xc3e6ee,0xf8ffff];
const CANOPY_CAP=16384;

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
  private ford = new Set<number>();
  private state?:State;
  private biomes="";
  private width=1;
  private height=1;
  private match="";
  private paused=false;
  private tracks = new Map<number,Track>();
  private selected = new Set<number>();
  private walls = new Set<number>();
  private forest = new Set<number>();
  private frosty = new Uint8Array(64*64);
  private wildlife = new Wildlife();
  private leaves: Batch;
  private wet = new Uint8Array(64*64); // 1 river, 2 lake, 3 bridge, 4 sea, 0 dry
  private shore = new Uint8Array(64*64); // dry banks and near-shore shallows
  private flow = {value:0};
  private waterInView = false;
  private lastRipple = 0;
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
  private passTiles=new Set<number>();
  private showConstruction=false;
  private boundaryAt:Point|null=null;
  private boundaryRadii?:number[];
  private motion:Batch;
  private lastTickAt=0;
  private movingSky=false;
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
      shader.uniforms.flow=this.flow;
      shader.fragmentShader="uniform float flow;\n"+shader.fragmentShader.replace("#include <map_fragment>", `
        #include <map_fragment>
        vec2 uvCells = vMapUv * vec2(textureSize(map, 0));
        vec2 cell = fract(uvCells);
        vec2 edge = min(cell, 1.0 - cell);
        float line = 1.0 - smoothstep(0.0, max(0.038, length(fwidth(uvCells)) * 0.55), min(edge.x, edge.y));
        float revealGrid = 1.0 - smoothstep(0.17, 0.36, length(fwidth(uvCells)));
        // The opaque ground texture's alpha stores the kind of visible water.
        if (diffuseColor.a < .85) {
          vec2 ripple = floor(uvCells * vec2(5., 12.));
          float speed = diffuseColor.a > .5 ? 2.8 : .9;
          float wave = sin(ripple.y * .83 + ripple.x*.71 - flow * speed)
                     + cos(ripple.x*.88 + ripple.y*.17 - flow*.55);
          diffuseColor.rgb *= 1. + wave * .043 + step(1.81,wave) * .28;
        } else diffuseColor.rgb *= 1.0 - line * revealGrid * 0.135;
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
    this.motion=mesh(box,flat,2048);
    this.cover=mesh(box,lit,4096);
    this.leaves=mesh(box,lit,CANOPY_CAP);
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
  private watershed(s:State) {
    const n=s.size;
    this.biomes=s.biomes;
    this.forest=new Set(s.forest);
    this.frosty=new Uint8Array(n*n);
    for(let i=0;i<n*n;i++)if(s.biomes[i]==="n"){
      for(const q of [i-n,i+n,i%n ? i-1:-1,(i+1)%n ? i+1:-1]) {
        if(q>=0 && q<n*n && s.biomes[q]!=="n") this.frosty[q]=1;
      }
    }
    const event=s.worldEvent;
    this.ford=new Set(event?.kind==="ford" && event.phase==="active" ? event.tiles : []);
    this.passTiles=new Set(s.passes);
    this.wet=new Uint8Array(n*n);
    this.shore=new Uint8Array(n*n);
    for(const i of s.river) this.wet[i]=1;
    for(const i of s.lakes) this.wet[i]=2;
    for(const i of s.sea ?? []) this.wet[i]=4;
    for(const i of s.bridges) this.wet[i]=3;
    for(let i=0;i<n*n;i++) {
      if(!this.wet[i]) continue;
      for(const q of [i-n, i+n, i%n ? i-1:-1, (i+1)%n ? i+1:-1]) {
        if(this.wet[q]===0) this.shore[i]=this.shore[q]=1;
      }
    }
  }
  listener():{center:Point;scale:number} {return {center:this.look,scale:this.scale};}
  private chart = false;
  get overview() {return this.chart;}
  set overview(visible: boolean) {
    this.chart = visible;
    this.dirty = true;
  }
  banner([x,z]:Point):Point {
    const p=new T.Vector3(x+.15,1.12,z-.13).project(this.camera);
    return [(p.x+1)*this.width/2,(1-p.y)*this.height/2];
  }
  construction(active:boolean):void {
    if(this.showConstruction===active)return;
    this.showConstruction=active;
    this.repaint(performance.now(),true);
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
  private pixelsPerTile() {
    return this.height * this.renderer.getPixelRatio() / (2 * this.scale);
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
  private coniferPatch(x:number,z:number) {
    const {biome,track,court,plazaEdge}=this.terrain(x,z);
    return biome>.06 && !track && !court && !plazaEdge;
  }
  private ground() {
    const t=new T.Color(), f=new T.Color(), n=this.size;
    if(this.tilesDirty){
      for(let i=0;i<n*n;i++){
        // Between river changes, only repaint tiles whose fog changed.
        if(this.paintedFog.length && this.paintedFog[i]===this.fog[i])continue;
        const x=i%n,z=Math.floor(i/n),v=this.fog[i] ?? "0";
        const roll=hash(i+1+this.seed);
        if(v==="0") t.setHex(0x172b3b).multiplyScalar(.92+roll*.13);
        else {
          const {biome,track,court,plazaEdge,axial}=this.terrain(x,z);
          const sand = this.biomes[i]==="s", edge = this.biomes[i]==="e";
          t.setHex(sand ? 0xc98d52 : edge ? 0x93904e : this.walls.has(i) ? 0x746e60 : 0x416954);
          t.lerp(f.setHex(sand ? 0xf3cb84 : edge ? 0xc5ac69 : 0x86a659),limit(.31+biome*.125+roll*.14,0,1));
          const snow=this.biomes[i]==="n";
          if(snow)t.setHex(0xc1dae8).lerp(f.setHex(0xf7fbf8),limit(.31+biome*.11+roll*.20,0,1));
          else if(this.frosty[i] && !sand)t.lerp(f.setHex(0xacc7c2),.27+roll*.33);
          if(track||court)t.lerp(f.setHex(snow?0x8ba7c4:0xb7aa86),court?.55:.35);
          if(this.forest.has(i))t.setHex(snow?0x446a74:0x194e40).multiplyScalar(.8+roll*.25);
          if(court && (x+z)%2===0) t.multiplyScalar(1.11);
          if(axial && (court || plazaEdge)) t.lerp(f.setHex(0xc5c4a4),.25);
          if(plazaEdge && !axial) t.lerp(f.setHex(0x59645f),.27);
          if(this.passTiles.has(i)) t.setHex(0xe2bb81).multiplyScalar(.92+.13*roll);
          if(this.wet[i]){
            const color = this.ford.has(i) ? 0x67b9ae : this.wet[i]===3 ? 0x905e39 : this.frosty[i] ? 0x489cbd : this.shore[i] ? 0x50b4ad
              : this.wet[i]===1 ? 0x2488a7 : this.wet[i]===4 ? 0x1b628b : 0x30789b;
            t.setHex(color).multiplyScalar(.92+roll*.17);
          }else if(this.shore[i] && !this.walls.has(i)){
            t.lerp(f.setHex(snow ? 0xb5e0ee : 0xceb884),.60+roll*.32);
          }
          if(v==="1") t.multiplyScalar(.47).lerp(f.setHex(0x263e50),.15);
        }
        t.convertLinearToSRGB();
        const p=i*4;
        this.groundPixels[p]=Math.round(limit(t.r,0,1)*255);
        this.groundPixels[p+1]=Math.round(limit(t.g,0,1)*255);
        this.groundPixels[p+2]=Math.round(limit(t.b,0,1)*255);
        this.groundPixels[p+3]=v!=="0" && this.wet[i]===1 ? 180 : v!=="0" && (this.wet[i]===2 || this.wet[i]===4) ? 80 : 255;
      }
      this.paintedFog=this.fog;
      this.groundTexture.needsUpdate=true;
      this.tilesDirty=false;
    }
    // Skip only details that project to 1–2 pixels. Preserve large bushes,
    // the whole bridge deck and every resource even on a low-resolution GPU.
    const detailed = this.pixelsPerTile() >= 18;
    let rocks=0,cover=0,leaves=0,light=1;
    const trees:Paint=(x,y,z,w,h,d,c,yaw)=>{
      if(leaves<CANOPY_CAP)this.draw(this.leaves,leaves++,x,y,z,w,h,d,t.setHex(c).multiplyScalar(light),yaw);
    };
    const tufts:Paint=(x,y,z,w,h,d,c,yaw)=>{
      if(cover<4096)this.draw(this.cover,cover++,x,y,z,w,h,d,t.setHex(c).multiplyScalar(light),yaw);
    };
    const modern=(this.state?.generator ?? 0)>=6, turned=this.state?.transposed;
    const occupied=new Set(this.state?.entities.filter(e=>e.side<0 || buildings.has(e.kind))
      .map(e=>e.pos[1]*n+e.pos[0]));
    this.waterInView=false;
    const [[left,north],[right,south]]=this.drawBounds;
    const edgeX=(this.scale*this.width/this.height+1.6)*SQ2;
    const edgeY=(this.scale+1.8)*SQ6;
    for(let z=Math.max(0,Math.floor(north)-3);z<=Math.min(n-1,Math.ceil(south)+3);z++){
      for(let x=Math.max(0,Math.floor(left)-3);x<=Math.min(n-1,Math.ceil(right)+3);x++){
        const dx=x-this.look[0],dz=z-this.look[1];
        if(Math.abs(dx-dz)>edgeX||Math.abs(dx+dz)>edgeY)continue;
        const i=z*n+x,v=this.fog[i];
        if(!v || v==="0")continue;
        const desert=this.biomes[i]==="s",snow=this.biomes[i]==="n";
        const roll=hash(i+1+this.seed), dim=v==="1"?.49:1;
        light=dim;
        if(this.wet[i]){
          this.waterInView=true;
          if(this.ford.has(i) && rocks+2<8192){
            t.setHex(0xc0ad86).multiplyScalar(dim);
            this.draw(this.rocks,rocks++,x-.12,.048,z+.10,.63,.11,.44,t,.08);
            this.draw(this.rocks,rocks++,x+.29,.058,z-.23,.31,.12,.32,t,.2);
          }else if(this.wet[i]===3 && rocks+5<8192){
            // Broad wooden deck; the paired edge posts show the whole playable crossing.
            t.setHex(roll>.5 ? 0xad7542:0xb9844b).multiplyScalar(dim);
            this.draw(this.rocks,rocks++,x,.042,z,.963,.096,.996,t);
            if(detailed){
              t.setHex(0xf1c382).multiplyScalar(dim);
              this.draw(this.rocks,rocks++,turned?x:x-.39,.094,turned?z-.39:z,
                turned?.93:.084,.013,turned?.084:.93,t);
            }
            const step=turned ? 1:n;
            const edge=this.wet[i-step]!==3?-1:this.wet[i+step]!==3?1:0;
            if(edge){
              t.setHex(0x6a4830).multiplyScalar(dim);
              const a=turned ? x+edge*.43:x, b=turned ? z:z+edge*.43;
              const px=turned ? a:a+.35, pz=turned ? b+.35:b;
              this.draw(this.rocks,rocks++,a,.14,b,turned?.1:.97,.16,turned?.97:.1,t);
              this.draw(this.rocks,rocks++,px,.24,pz,.14,.37,.14,t);
              t.setHex(0xffcc79).multiplyScalar(dim);
              this.draw(this.rocks,rocks++,px,.44,pz,.15,.05,.15,t);
            }
          } else if(this.frosty[i] && this.wet[i]!==3 && roll>.41 && detailed){
            // Snowy banks have small broken floes. The deeper blue channel
            // remains open water; only the wooden deck/ford denotes a crossing.
            tufts(x-.16,.024,z+.11,.39,.057,.27,0xc6f3fd,.06);
            if(roll>.67)tufts(x+.23,.012,z-.18,.20,.034,.15,0x9fe0f0,.27);
          } else if(detailed && roll>.68 && cover+2<4096) {
            t.setHex(this.shore[i]?0xb2e6c6:0x7dc7cf).multiplyScalar(dim);
            this.draw(this.cover,cover++,x-.1,.01,z+.15,.27+roll*.13,.02,.05,t,-.2);
            if(roll>.85)this.draw(this.cover,cover++,x+.18,.01,z-.03,.21,.02,.045,t,-.2);
          }
        }else if(this.forest.has(i)){
          canopy(trees,x,z,snow,roll,hash(i*79+this.seed),detailed);
        }else if(this.walls.has(i)){
          if(rocks+2>=8192)continue;
          // Lift the spine where neighbouring slopes meet, leave pass edges low.
          const neighbors = [i-1,i+1,i-this.size,i+this.size].filter(p=>this.walls.has(p) && !this.forest.has(p) && !this.wet[p]).length;
          const crest = this.passTiles.size > 0 && neighbors === 4;
          const h = this.passTiles.size ? .26+.17*neighbors+.35*roll+(crest?.36+.42*roll:0) : .31+.40*roll;
          t.setHex(desert?0xa05b3a:snow?0x536481:0x65727a).multiplyScalar(dim);
          this.draw(this.rocks,rocks++,x,h*.5,z,.98,h,.98,t);
          if(this.scale<23 && (crest || roll>.34)){
            t.setHex(snow ? 0xe7f4ff : crest && roll>.36 ? (desert?0xffd49a:0xe6f4f3) : (desert?0xcf8853:0x9ca9aa)).multiplyScalar(dim);
            this.draw(this.rocks,rocks++,x-.095,h+.09,z+.075,.79,.18+roll*.12,.72,t);
          }
          if(detailed && cover+2<4096 && roll>.65){
            t.setHex(desert?0xe8a967:0xb7b5a2).multiplyScalar(dim);
            this.draw(this.cover,cover++,x+.25,h+.11,z-.25,.25,.23,.24,t);
            this.draw(this.cover,cover++,x+.32,h+.18,z-.05,.17,.13,.19,t);
          }
        }else if(snow && detailed && !occupied.has(i) && !this.passTiles.has(i)){
          if(roll>.79){
            tufts(x+.27,.046,z-.21,.25,.11,.21,0x8ea7b8);
            tufts(x+.27,.109,z-.21,.25,.043,.19,0xf6ffff);
          }else if(roll<.076){
            tufts(x-.33,.11,z+.26,.12,.19,.12,0x667f80);
            tufts(x-.33,.23,z+.26,.25,.18,.24,0x387070);
            tufts(x-.33,.34,z+.26,.17,.105,.17,0xeafaff);
          }
        }else if(this.shore[i] && detailed && cover+4<4096){
          if(roll>.44){
            t.setHex(0x899e49).multiplyScalar(dim);
            for(let k=0;k<3;k++){
              const a=.16+hash(i+k*35)*.24;
              this.draw(this.cover,cover++,x-.34+.08*k,a/2,z+.26+.05*k,.052,a,.068,t);
            }
          }else{
            t.setHex(0x988b74).multiplyScalar(dim);
            this.draw(this.cover,cover++,x+.32,.065,z-.30,.25,.13,.25,t,.45);
            this.draw(this.cover,cover++,x+.21,.042,z-.13,.14,.084,.11,t,.32);
          }
        }else if(modern && this.biomes[i]==="f" && !this.passTiles.has(i) &&
          !occupied.has(i) && cover+3<=4096 && roll>(detailed ? .29 : .60) &&
          this.scale<23 && this.coniferPatch(x,z)){
          // Short, dark saplings occupy one corner, never the walkable centre.
          // Only tall resource trees are selectable and can be harvested.
          const a=x+(hash(i*31)>.5 ? -.29:.29), b=z+(hash(i*11)>.5 ? -.28:.28);
          const h=.39+roll*.21;
          t.setHex(0x714f32).multiplyScalar(dim);
          this.draw(this.cover,cover++,a,h*.19,b,.084,h*.38,.084,t);
          t.setHex(roll>.72 ? 0x205245:0x275941).multiplyScalar(dim);
          this.draw(this.cover,cover++,a,h*.49,b,.35,h*.42,.35,t);
          t.setHex(roll>.72 ? 0x418266:0x43784a).multiplyScalar(dim);
          this.draw(this.cover,cover++,a,h*.81,b,.21,h*.43,.21,t);
        }else if(!snow && !occupied.has(i) && this.scale<18 && (detailed ? roll>.66 : roll>.83 && roll<.91) && cover+4<4096){
          const {biome,track,court}=this.terrain(x,z);
          if(track||court)continue;
          // Low edge tufts stay below units and leave the centre of every cell open.
          const a=hash(i*31)> .5 ? -.35:.35,b=hash(i*11)>.5?-.31:.31;
          if(desert){
            if(roll>.90){
              t.setHex(roll>.97?0x99894a:0xb67946).multiplyScalar(dim);
              this.draw(this.cover,cover++,x+a,.064,z+b,.18,.12,.16,t,.14);
              t.setHex(0xefcb87).multiplyScalar(dim);
              this.draw(this.cover,cover++,x+a*.54,.043,z+b,.11,.081,.11,t,.28);
            }else if(detailed){
              t.setHex(0xe4b879).multiplyScalar(dim);
              this.draw(this.cover,cover++,x+a*.47,.017,z+b*.42,.36,.025,.048,t,.3);
            }
            continue;
          }
          if(detailed && roll>.925 && !this.passTiles.has(i)){
            meadow(tufts,x+a*.81,z+b*.81,hash(i*37),hash(i*19+this.seed));
            continue;
          }
          if(roll>.83 && roll<.91){
            t.setHex(0x416438).multiplyScalar(dim);
            this.draw(this.cover,cover++,x+a*.81,.095,z+b*.81,.29,.19,.27,t);
            t.setHex(0x83a44a).multiplyScalar(dim);
            this.draw(this.cover,cover++,x+a*.87,.22,z+b*.91,.20,.10,.19,t);
            continue;
          }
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
    this.upload(this.leaves,leaves);
    this.dirty=true;
  }
  update(s:State):void {
    const now=performance.now();
    const changed=this.match!==s.match;
    const reshaped=changed || this.state?.terrainRevision!==s.terrainRevision;
    if(changed || this.state?.tick !== s.tick || this.paused !== s.paused) this.lastTickAt=now;
    this.wildlife.update(s,changed || !this.state || s.tick<this.state.tick);
    this.state=s;
    this.paused=s.paused;
    if(changed){
      this.match=s.match; this.tracks.clear(); this.selected.clear(); this.markAt=null;
      this.homes=s.homes.filter(([x,y])=>x>=0 && y>=0);
      this.seed=(s.options.seed ?? 0)|0; // Cosmetic variation only. LAN guests do not receive the map seed.
      this.setBoard(s.size || 64);
      this.look=[...(this.homes[0] ?? [9,32])];
      this.scale=START_SCALE;
      this.view();
    }
    if(reshaped){this.walls=new Set(s.walls);this.watershed(s);this.paintedFog="";}
    if(reshaped || s.fog!==this.fog){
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
    const gameTick=this.state?clockTick(this.state,now,this.lastTickAt):0;
    const distant = this.scale > 23 || this.pixelsPerTile() < 16;
    for(const t of this.tracks.values()){
      const e=t.e, node=isNode(e.kind), base=buildings.has(e.kind);
      if(!alloc && node) continue;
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
        if(node && (Math.abs(x-this.look[0]-z+this.look[1])>(this.scale*this.width/this.height+2)*SQ2 ||
            Math.abs(x-this.look[0]+z-this.look[1])>(this.scale+2)*SQ6))continue;
        if(Math.max(x,ex)<left-2 || Math.min(x,ex)>right+2 || Math.max(z,ez)<north-2 || Math.min(z,ez)>south+2)continue;
      } else if(t.first[0]===-1)continue;
      active ||= moving || working;
      const phase=now*.008+e.id;
      const hit=!base && e.hit ? attackPose(e,gameTick,this.state!.hz) : null;
      const tx=hit?.x ?? 0, tz=hit?.z ?? 0;
      const bob=moving ? .028+.025*Math.sin(phase*1.6) : working&&!base&&!hit ? .018+.018*Math.sin(phase) : 0;
      const yaw=node||base?0:hit?.yaw??t.yaw;
      const cs=Math.cos(yaw), sn=Math.sin(yaw);
      const roll = hash(e.id*57+this.seed);
      const built=base ? .22+.78*e.progress : e.kind==="wood" ? (this.biomes[z*this.size+x]==="f" ? .91+roll*.49 : .79+roll*.29) :
        node ? (e.hp ? .68+.32*e.hp/e.maxHp:.14) : 1;
      const isCactus=e.kind==="wood" && this.biomes[z*this.size+x]==="s";
      const spread=e.kind==="wood" && !isCactus ? 1.11 : 1;
      const pine=e.kind==="wood" && this.biomes[z*this.size+x]==="n";
      const parts = isCactus ? distant ? distantCactus : cactus
        : pine && distant ? farSnow : isNode(e.kind) && distant ? farNodes[e.kind]
        : e.kind==="wood" && (this.state?.generator ?? 0)>=7 ? timber[pine?2:roll>.58?1:0]
        : e.kind==="wood" && roll>.66 ? broadleaf : art[e.kind];
      const dim = node && this.fog[z*this.size+x]==="1";
      parts.forEach(([a,y,b,w,h,d,p=0,shape=0,angle=0],pi)=>{
        if(alloc) t.first[pi]=this.used[shape]<8192 ? this.used[shape]++ : -1;
        if(t.first[pi]<0)return;
        const hue = this.paint(t,p);
        this.draw(this.pieces[shape],t.first[pi],x+a*cs+b*sn+tx,y*built+bob,z+b*cs-a*sn+tz,
          w*spread,h*built,d*spread,dim?this.c.setHex(hue).multiplyScalar(.44):hue,yaw+angle);
      });
      const selected=this.selected.has(e.id), faction=e.side>=0;
      if(alloc) { t.indicator=[]; t.indicator[0]=this.padUsed<4096?this.padUsed++:-1; }
      const forest=e.kind==="wood" && !isCactus;
      const pad=(selected?1:base?.93:forest?.96:isCactus?.45:.67)*(this.software?.87:1);
      if(t.indicator[0]>=0) this.draw(this.pads,t.indicator[0],x+(forest&&!selected?.13:0),.009,z,pad,.012,pad,selected?0xeaffd1:isCactus?0x98603d:this.shadowColor);
      let it=1;
      const indicator=(a:number,y:number,b:number,w:number,h:number,d:number,col:number,rot=0)=>{
        if(alloc) t.indicator[it]=this.indicUsed<12288?this.indicUsed++:-1;
        const index=t.indicator[it++];
        if(index>=0)this.draw(this.indicators,index,a,y,b,w,h,d,col,rot);
      };
      // Each consecutive pair shares a motif count; shape distinguishes its members.
      if(faction){
        const glyph=(e.side>>1) + 1;
        const diamond=e.side%2===0;
        const tileX=x+.33,tileZ=z+.32,col=this.paint(t,1);
        indicator(tileX,.025,tileZ,.15+glyph*.10,.024,.20,0x242f38);
        for(let g=0;g<glyph;g++){
          const a=tileX+(g-(glyph-1)/2)*.096;
          indicator(a,.043,tileZ,diamond?.064:.081,.016,diamond?.075:.039,col,diamond?Math.PI/4:-.40);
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
        const y=e.kind==="tower" ? 1.65 : base ? 1.12 : .69;
        // The bar follows the screen horizontal rather than the diagonal tile grid.
        const shift=(ratio-1)*.35/SQ2;
        indicator(x,y,z,.74,.048,.12,0x202c2e,Math.PI/4);
        indicator(x+shift,y+.031,z-shift,.70*ratio,.032,.082,e.progress<1?0xf9d384:ratio<.35?0xff735e:this.paint(t,1),Math.PI/4);
      }
      if(base&&e.progress<1){
        const color=working&&Math.sin(phase)>.15 ? 0xf2ce82:0x9e8d63;
        for(const a of [-.42,.42]) for(const b of [-.40,.40]) indicator(x+a,.27,z+b,.06,.54,.06,color);
      }
      if(e.offline) for(const sign of [-1,1]) indicator(x,.99,z,.76,.05,.085,0xff7663,sign*Math.PI/4);
      if(e.kind==="tower" && e.progress===1 && !e.offline) {
        // Warm pool and lit windows: visual only, never a source of map visibility.
        indicator(x,.033,z,1.70,.022,1.70,0x927341);
        indicator(x,.042,z,1.26,.022,1.26,0xc39449);
      }
      if(e.kind==="port" && e.shipReady && e.progress===1) {
        const [dx,dz]=([[1,0],[0,1],[-1,0],[0,-1]].find(([a,b])=>
          x+a>=0 && x+a<this.size && this.wet[(z+b)*this.size+x+a]===4) ?? [0,1]);
        const cx=x+.83*dx,cz=z+.83*dz;
        const yaw=Math.atan2(dx,dz);
        indicator(cx,.14,cz,.51,.22,.93,0x173644,yaw);
        indicator(cx,.26,cz,.54,.10,.95,this.paint(t,0),yaw);
        indicator(cx+dx*.28,.36,cz+dz*.28,.35,.17,.29,0x9beaff,yaw);
      }
      if(e.charge) indicator(x,.91,z,.23,.13,.23,0xffbf22);
      if(e.cargo) indicator(x+.19,.28+bob,z+.12,.14,.14,.14,rockPalette[cargoPaint[e.cargo.kind]]);
    }
    if(alloc && this.state) this.landmarks(this.state);
    if(wrote) {
      this.pieces.forEach((m,i)=>this.upload(m,this.used[i]));
      this.upload(this.pads,this.padUsed);this.upload(this.indicators,this.indicUsed);
      this.dirty=true;
    }
    this.animated=active;
  }
  // Small public overlays share the existing indicator batch, even in spectator mode.
  private landmarks(s:State):void {
    const x=(p:number)=>p%s.size, z=(p:number)=>Math.floor(p/s.size);
    const block=(a:number,h:number,b:number,w:number,v:number,d:number,col:number,rot=0)=>{
      if(this.indicUsed<12288) this.draw(this.indicators,this.indicUsed++,a,h,b,w,v,d,col,rot);
    };
    const circle=(p:number,r:number,col:number)=>{
      const count=Math.ceil(8*r);
      for(let j=0;j<count;j++){
        const yaw=2*Math.PI*j/count;
        block(x(p)+Math.sin(yaw)*r,.14,z(p)+Math.cos(yaw)*r,.49,.055,.095,col,yaw);
      }
    };
    const player=s.teams[0];
    if(player?.campaign && this.showConstruction) {
      for(const hq of activeBases(s)) {
        const [cx,cy]=hq.pos, r=player.buildRadius;
        for(let dx=-r;dx<=r;dx++) {
          const dy=Math.floor(Math.sqrt(r*r-dx*dx));
          for(const [x,y] of [[dx,dy],[dx,-dy],[dy,dx],[-dy,dx]]) {
            const col=cx+x,row=cy+y;
            if(col>=0&&col<s.size&&row>=0&&row<s.size) block(col,.18,row,.76,.062,.76,0xb6ff79);
          }
        }
      }
    }
    if(player?.campaign && [...this.selected].some(id=> {
      const e=this.tracks.get(id)?.e;
      return e?.side === 0 && requiresMark(player, e);
    })) {
      for(const mark of player.marks) {
        circle(mark.pos,mark.radius,0x75fff7);
        block(x(mark.pos),.12,z(mark.pos),.78,.09,.78,0x75fff7);
      }
    }
    for(const post of s.posts ?? (s.post ? [s.post] : [])){
      const a=x(post.pos), b=z(post.pos);
      const flag=!post.visible ? 0xffdb70 : post.contested ? 0xff825d : post.owner==null ? 0xffdb70 : palettes[post.owner][0];
      circle(post.pos,post.radius,flag);
      // A walk-through striped market awning. The open centre remains passable.
      for(const i of [-1,1]) for(const j of [-1,1])
        block(a+i*.60,.55,b+j*.54,.09,1.10,.09,0x885034);
      for(let i=-3;i<=3;i++){
        const stripe=i%2 ? 0xd35438:0xffe6b2;
        block(a+i*.24,1.13,b,.24,.2,1.54,stripe);
        block(a+i*.24,1.30,b,.24,.17,.95,stripe);
        block(a+i*.24,1.44,b,.24,.13,.45,stripe);
      }
      block(a,1.87,b,.057,.84,.057,0x573527);
      block(a+.25,2.1,b,.51,.28,.055,flag);
      for(const k of [-1,1]) {
        block(a+k*.82,.23,b+.63,.31,.39,.38,0x9d6136);
        block(a+k*.82,.46,b+.63,.32,.09,.39,0xffc168);
      }
    }
    const lab=s.laboratory;
    if(lab){
      const a=x(lab.pos), b=z(lab.pos);
      const flag=!lab.visible ? 0xbb95ff : lab.contested ? 0xff825d : lab.owner==null ? 0xbb95ff : palettes[lab.owner][0];
      circle(lab.pos,lab.radius,flag);
      // Broken twin arches over an open plaza, vines on the short side,
      // suspended violet glass and a white cross seen from either face.
      block(a,.029,b,1.81,.062,1.81,0x374555);
      block(a,.063,b,1.31,.048,1.31,0x506273);
      for(const i of [-1,1]){
        for(const j of [-1,1]){
          const u=a+i*.67,v=b+j*.67, height=i===1 && j===1 ? .46 : 1.17;
          block(u,.18,v,.39,.30,.39,0x243241);
          block(u,height*.5+.2,v,.26,height,.26,0x78838d);
          block(u,height+.18,v,.33,.105,.33,flag);
          block(u,height+.28,v,.37,.12,.37,0x394659);
        }
        block(a,1.40,b+i*.68,1.55,.18,.26,0x404a68);
        block(a+i*.66,1.40,b,.23,.18,1.45,0x404a68);
        block(a+i*.63,.16,b,.15,.13,.73,0x638d54);
      }
      block(a,.87,b,.52,.57,.52,0x734bbb,.785);
      block(a,.92,b,.44,.42,.44,0xd1bbff,.785);
      block(a,1.52,b,.90,.17,.90,0xac86ec);
      block(a,1.67,b,.78,.17,.78,0x6d4aaa);
      block(a,1.91,b,.63,.14,.15,0xeeffff);
      block(a,1.91,b,.15,.14,.63,0xeeffff);
      block(a,1.99,b,.15,.45,.15,0xeeffff);
      block(a+.68,.83,b+.68,.41,.09,.41,0x719649);
      block(a+.79,.57,b+.84,.13,.43,.09,0x538153);
    }
    for(const zone of s.effects) circle(zone.pos,zone.radius,zone.kind==="fusion"?0xcc7dff:0xff654e);
    for(const id of this.selected) {
      const e=this.tracks.get(id)?.e;
      if(e?.kind!=="tower" || e.progress<1)continue;
      const p=e.pos[1]*s.size+e.pos[0];
      circle(p,15,0x63dbee);
      circle(p,6,0xffbb60);
    }
    if(this.boundaryAt && s.teams[0]) {
      const [cx,cy] = this.boundaryAt;
      for(const radius of this.boundaryRadii ?? [s.teams[0].radius]) {
        // Draw the exact integer edge accepted by the server.
        for(let dx=-radius;dx<=radius;dx++){
          const dy=Math.floor(Math.sqrt(radius*radius-dx*dx));
          for(const [a,b] of [[dx,dy],[dx,-dy],[dy,dx],[-dy,dx]]){
            const x=cx+a,y=cy+b;
            if(x>=0 && y>=0 && x<s.size && y<s.size) block(x,.18,y,.67,.085,.67,0xffdc58);
          }
        }
      }
    }
  }
  boundary(at:Point|null,radii?:number[]):void {
    this.boundaryRadii=radii;
    this.boundaryAt=at;
    this.repaint(performance.now(), true);
  }
  private tint(kind:string) {
    return kind==="fusion" ? 0xc870ff : kind==="pulse" ? 0x7af9ff : kind==="sun" ? 0xffc539 : 0xff6d3e;
  }

  private sky(now:number) {
    const s=this.state;
    if(!s)return;
    const tick=clockTick(s,now,this.lastTickAt);
    const frames=airframes(s,tick);
    const ships = s.teams.flatMap((team,side)=>team?.ship ? [{side, ship:team.ship}] : []);
    const contacts=s.otherShips ?? [];
    let used=0;
    const box=(x:number,y:number,z:number,w:number,h:number,d:number,color:number,yaw=0)=>{
      if(used<2048)this.draw(this.motion,used++,x,y,z,w,h,d,color,yaw);
    };
    actions(s,tick,palettes,box);
    const time=tick/s.hz;
    for(const p of contacts) {
      if(s.fog[p]!=="2")continue;
      const x=p%s.size,z=Math.floor(p/s.size);
      box(x,.15,z,.62,.27,1.18,0x243245);
      box(x,.31,z,.68,.11,1.08,0xff796a);
      box(x,.42,z+.38,.49,.21,.36,0xd7e9dd);
      box(x,.50,z+.48,.38,.10,.16,0x63dbee);
    }
    for(const {side,ship} of ships) {
      const pose=shipPose(ship,tick,s.size,s.fog,s.options.mode === "play" && side === 0);
      if(!pose)continue;
      const {x,z,dx,dz,yaw}=pose;
      const drift=.02*Math.sin(time*3+side), tint=palettes[side][0];
      box(x,.15+drift,z,.62,.27,1.18,0x173644,yaw);
      box(x,.31+drift,z,.68,.11,1.08,tint,yaw);
      box(x+dx*.38,.41+drift,z+dz*.38,.49,.21,.36,0xd7e9dd,yaw);
      box(x+dx*.48,.49+drift,z+dz*.48,.38,.10,.16,0x63dbee,yaw);
      box(x-dx*.29,.39+drift,z-dz*.29,.48,.11,.39,0x9f6946,yaw);
      box(x-dx*.33,.56+drift,z-dz*.33,.07,.36,.07,0x173644,yaw);
      box(x-dx*.32,.70+drift,z-dz*.32,.28,.13,.065,tint,yaw);
      if(dx || dz) for(const side of [-1,1]) {
        const wx=x-dx*.70+dz*side*.28, wz=z-dz*.70-dx*side*.28;
        box(wx,.018,wz,.081,.021,.42,0x81d0d5,yaw+side*.31);
      }
    }
    for(const {kind,side,pos:[x,z],height:y,phase:f} of frames) {
      const paint=side<0 ? this.tint(kind) : palettes[side][0];
      const dark=0x203445, glass=0x9ceeff, white=0xfff5df;
      box(x,.07,z,.55,.036,.54,0x243b3d);
      if(kind==="drone"){
        box(x,y,z,.64,.28,.45,paint);
        box(x,y+.13,z,.44,.12,.38,white);
        box(x,y-.07,z+.26,.25,.16,.13,dark);
        box(x,y-.07,z+.34,.13,.09,.04,glass);
        for(const a of [-1,1]) for(const b of [-1,1]){
          box(x+a*.35,y,z+b*.26,.27,.068,.25,dark);
          box(x+a*.47,y+.09,z+b*.34,.10,.20,.10,paint);
          box(x+a*.47,y+.21,z+b*.34,.54,.04,.08,white, time*18*a*b);
        }
      } else if(kind==="transport"){
        box(x,y,z,.75,.53,1.15,paint);
        box(x,y+.08,z+.45,.68,.39,.45,dark);
        box(x,y+.11,z+.55,.70,.25,.31,glass);
        box(x,y+.08,z-.87,.19,.19,.92,paint);
        box(x,y+.24,z-1.23,.12,.55,.26,white);
        box(x,y+.32,z,.16,.37,.16,dark);
        for(const a of [-1,1]){
          box(x+a*.30,y-.30,z,.08,.28,.07,dark);
          box(x+a*.30,y-.42,z,.09,.08,1.24,white);
          box(x+a*.39,y+.06,z-.10,.04,.24,.46,dark);
          box(x,y+.55,z,2.4,.046,.09,white,time*13+a*Math.PI/4);
        }
        box(x+.10,y+.29,z-1.23,.07,.06,.47,dark,time*18);
      } else {
        // Toy silhouettes: bright cap, stepped body and short blinking ribbon.
        const violet=kind==="fusion";
        const width=violet?.57:kind==="sun"?.50:kind==="pulse"?.36:.28;
        box(x,y,z,width,.70,width,white);
        box(x,y+.39,z,width*.86,.18,width*.86,paint);
        box(x,y+.51,z,width*.5,.13,width*.5,paint);
        box(x,y-.27,z,width+.07,.14,width+.07,dark);
        for(const a of [-1,1]) box(x+a*width*.66,y-.21,z,.17,.38,.16,paint);
        if(kind==="pulse")box(x,y+.04,z,.59,.13,.59,glass);
        if(violet)for(const d of [-1,1])box(x,y+.13*d,z,.67,.085,.67,paint,time*d);
        if(kind==="sun")box(x,y+.10,z,.59,.29,.59,paint);
        for(let i=0;i<4;i++) {
          const d=.27-i*.05;
          box(x,y-.43-i*.18-.05*Math.cos(23*time),z,d,.18,d,i%2 ? paint:0xffe786);
        }
        if(f<.18) for(let i=0;i<6;i++) {
          box(x+.66*Math.cos(i),.5+f*2,z+.66*Math.sin(i),.24,.26,.24,0xffd897);
        }
      }
    }
    this.wildlife.draw(s,tick,box,this.look[0],this.look[1],
      (this.scale*this.width/this.height+1)*SQ2,(this.scale+1)*SQ6,this.pixelsPerTile()>=18);
    if(!this.movingSky && !used)return;
    this.movingSky=!!used;
    this.upload(this.motion,used);
    this.dirty=true;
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
      if(t.first[0]===-1)continue;
      const size=buildings.has(t.e.kind)?.52:t.e.kind==="wood"?.57:.24;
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
    if(this.overview) {
      this.raf=requestAnimationFrame(this.frame);
      return;
    }
    if(this.groundDirty){this.ground();this.repaint(now,true);}
    else if(this.animated) this.repaint(now,false);
    this.sky(now);
    if(this.markAt){
      const p=(now-this.markStart)/650;
      if(p>=1){this.markAt=null;this.marker.count=0;}
      else if(p>=0){
        this.draw(this.marker,0,this.markAt[0],.025,this.markAt[1],.40+1.15*p,1,.40+1.15*p,this.c.setHex(0xc4f9d5).lerp(new T.Color(0x52766a),p));
        this.upload(this.marker,1);
      }
      this.dirty=true;
    }
    if(this.waterInView && !this.paused && now-this.lastRipple>80){
      this.flow.value=now*.001;
      this.lastRipple=now;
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
