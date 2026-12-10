export const vertexShader = `
varying vec2 uvScreen;
void main(){uvScreen=uv;gl_Position=vec4(position.xy,0.999,1.);}
`;
export const fragmentShader = `
uniform float time;
varying vec2 uvScreen;
float hash(vec2 p){
  p=fract(p*vec2(123.34,456.21));
  p+=dot(p,p+45.32);
  return fract(p.x*p.y);
}
float noise(vec2 p){
  vec2 i=floor(p),f=fract(p);
  f=f*f*(3.0-2.0*f);
  return mix(mix(hash(i),hash(i+vec2(1.,0.)),f.x),
    mix(hash(i+vec2(0.,1.)),hash(i+vec2(1.,1.)),f.x),f.y);
}
float fbm(vec2 p){
  float value=0.0,weight=.5;
  for(int i=0;i<5;i++){
    value+=noise(p)*weight;
    p=p*2.03+vec2(17.1,9.2);
    weight*=.5;
  }
  return value;
}
void main(){
  vec2 p=uvScreen;
  float clouds=fbm(vec2(p.x*1.2,p.y)*2.6+vec2(time*.009,-time*.007));
  float fold=p.y-.69+.13*sin(p.x*4.0+time*.028)+.04*sin(p.x*9.0-time*.018);
  float aurora=exp(-abs(fold+(.5-clouds)*.1)*12.0)*smoothstep(.02,.96,p.x);
  float second=exp(-abs(p.y-.34+.09*sin(p.x*3.1-time*.022)+(clouds-.5)*.09)*9.0);
  float haze=smoothstep(.48,.9,clouds)*.18;
  float coreGlow=exp(-4.0*length((p-vec2(.77,.54))*vec2(1.0,1.18)));
  vec3 voidBlack=vec3(.0035,.0035,.007);
  vec3 indigo=vec3(.012,.01,.038);
  vec3 amethyst=vec3(.12,.078,.2);
  vec3 silver=vec3(.18,.22,.28);
  vec3 cyan=vec3(.035,.16,.22);
  vec3 color=voidBlack+indigo*(.52+aurora*.5+second*.18+haze);
  color+=amethyst*(aurora*.34+coreGlow*.11);
  color+=silver*(aurora*.035+second*.018);
  color+=cyan*(second*coreGlow*.07);
  float grain=(hash(gl_FragCoord.xy+fract(time)*8192.0)-.5)*.006;
  float vignette=1.0-.34*smoothstep(.28,.92,length((p-.5)*vec2(.82,1.)));
  gl_FragColor=vec4(color*vignette+grain,1.);
}`;
