/** Interpolate over the server's contiguous water cells, never across dry land. */
export function shipPose(
  ship: { path: number[]; start: number; end: number },
  tick: number,
  size: number,
  fog: string,
  owned = false,
) {
  const {path}=ship;
  if (!path.length) return null;
  const time=Math.max(0,Math.min(1,(tick-ship.start)/Math.max(1,ship.end-ship.start)));
  const f=time*(path.length-1);
  // Hidden ships must not become visible merely because the camera moved.
  if (!owned && fog[path[Math.round(f)]]!=="2") return null;
  const i=Math.min(Math.floor(f),Math.max(0,path.length-2)), mix=f-i;
  const a=path[i], b=path[i+1] ?? a;
  const ax=a%size, az=Math.floor(a/size), dx=b%size-ax, dz=Math.floor(b/size)-az;
  return {x:ax+dx*mix,z:az+dz*mix,dx,dz,yaw:Math.atan2(dx,dz)};
}
