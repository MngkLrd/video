/* WebGL2 multi-layer compositor for Twitch AI Clipper.
 * Preview composition and masks run on WebGL2. Final MP4 remains deterministic FFmpeg output.
 */
(() => {
  'use strict';

  const MAX_MASKS = 16;
  const VERTEX = `#version 300 es
    in vec2 a_position;
    out vec2 v_uv;
    void main(){ v_uv=(a_position+1.0)*0.5; gl_Position=vec4(a_position,0.0,1.0); }
  `;

  const LAYER_FRAGMENT = `#version 300 es
    precision highp float;
    in vec2 v_uv;
    out vec4 outColor;
    uniform sampler2D u_video;
    uniform vec2 u_videoSize;
    uniform vec2 u_outputSize;
    uniform int u_mode;
    uniform float u_scale;
    uniform vec2 u_offset;
    uniform bool u_mirror;
    uniform float u_opacity;
    uniform float u_bgBlur;
    uniform bool u_drawBackground;

    uniform sampler2D u_blurred;
    void main(){
      float srcAspect=u_videoSize.x/max(1.0,u_videoSize.y);
      float outAspect=u_outputSize.x/max(1.0,u_outputSize.y);
      vec4 result=vec4(0.0);
      if(u_mode==2 && u_drawBackground)result=texture(u_blurred,v_uv);
      vec2 fit=vec2(1.0);
      if(u_mode==1){
        if(srcAspect>outAspect)fit.x=srcAspect/outAspect;else fit.y=outAspect/srcAspect;
      }else{
        if(srcAspect>outAspect)fit.y=outAspect/srcAspect;else fit.x=srcAspect/outAspect;
      }
      vec2 uv=(v_uv-0.5-vec2(u_offset.x,-u_offset.y))/(fit*max(0.01,u_scale))+0.5;
      if(u_mirror)uv.x=1.0-uv.x;
      if(all(greaterThanEqual(uv,vec2(0.0)))&&all(lessThanEqual(uv,vec2(1.0))))result=texture(u_video,uv);
      result.a*=u_opacity;
      outColor=result;
    }
  `;

  const MASK_FRAGMENT = `#version 300 es
    precision highp float;
    in vec2 v_uv;
    out vec4 outColor;
    uniform sampler2D u_base;
    uniform vec2 u_resolution;
    uniform int u_maskCount;
    uniform vec4 u_masks[${MAX_MASKS}];
    uniform vec4 u_maskParams[${MAX_MASKS}];
    uniform vec4 u_maskColors[${MAX_MASKS}];
    uniform vec4 u_selection;
    uniform bool u_showSelection;
    vec4 blur9(vec2 uv,float radius){
      vec2 d=1.0/u_resolution;
      vec4 c=texture(u_base,uv)*0.25;
      c+=texture(u_base,uv+vec2(d.x,0.0)*radius*1.384615)*0.125;
      c+=texture(u_base,uv-vec2(d.x,0.0)*radius*1.384615)*0.125;
      c+=texture(u_base,uv+vec2(0.0,d.y)*radius*1.384615)*0.125;
      c+=texture(u_base,uv-vec2(0.0,d.y)*radius*1.384615)*0.125;
      c+=texture(u_base,uv+d*radius*2.2)*0.0625;
      c+=texture(u_base,uv-d*radius*2.2)*0.0625;
      c+=texture(u_base,uv+vec2(d.x,-d.y)*radius*2.2)*0.0625;
      c+=texture(u_base,uv+vec2(-d.x,d.y)*radius*2.2)*0.0625;
      return c;
    }
    void main(){
      vec2 p=vec2(v_uv.x,1.0-v_uv.y);
      vec4 base=texture(u_base,v_uv);
      vec4 color=base;
      for(int i=0;i<${MAX_MASKS};i++){
        if(i>=u_maskCount)break;
        vec4 r=u_masks[i],prm=u_maskParams[i];
        float alpha=0.0;
        if(prm.x<0.5){
          vec2 d=min(p-r.xy,r.xy+r.zw-p)*u_resolution;
          float edge=min(d.x,d.y);
          alpha=prm.z>0.5?smoothstep(0.0,prm.z,edge):step(0.0,edge);
        }else{
          vec2 q=(p-(r.xy+r.zw*0.5))/max(r.zw*0.5,vec2(0.0001));
          float dist=length(q);
          float feather=prm.z/max(1.0,min(r.z*u_resolution.x,r.w*u_resolution.y)*0.5);
          alpha=feather>0.0001?1.0-smoothstep(1.0-feather,1.0,dist):step(dist,1.0);
        }
        if(alpha<=0.001)continue;
        vec4 fx=base;
        if(prm.y<0.5){fx=blur9(v_uv,max(1.0,prm.w));}
        else if(prm.y<1.5){
          float cell=max(3.0,prm.w);
          vec2 grid=floor(v_uv*u_resolution/cell)*cell+cell*0.5;
          fx=texture(u_base,grid/u_resolution);
        }else{fx=vec4(u_maskColors[i].rgb,base.a);alpha*=u_maskColors[i].a;}
        color=mix(color,fx,alpha);
      }
      if(u_showSelection){
        vec2 d=min(p-u_selection.xy,u_selection.xy+u_selection.zw-p)*u_resolution;
        float edge=min(d.x,d.y);
        if(edge>=0.0&&edge<2.2)color.rgb=mix(color.rgb,vec3(0.93,0.83,1.0),0.92);
      }
      // Preserve transparent pixels on a layer so masks do not create opaque boxes.
      outColor=vec4(color.rgb,base.a);
    }
  `;

  const COPY_FRAGMENT = `#version 300 es
    precision highp float;
    in vec2 v_uv;
    out vec4 outColor;
    uniform sampler2D u_image;
    uniform int u_transition;
    uniform float u_progress;
    uniform float u_dip;
    uniform float u_dipColor;
    void main(){
      vec2 uv=v_uv;
      if(u_transition==1)uv.x-=1.0-u_progress;
      if(u_transition==2)uv.x+=1.0-u_progress;
      if(uv.x<0.0||uv.x>1.0||(u_transition==3&&v_uv.x<1.0-u_progress)||(u_transition==4&&v_uv.x>u_progress)){
        outColor=vec4(0.0);return;
      }
      vec4 c=texture(u_image,uv);
      c.rgb=mix(c.rgb,vec3(u_dipColor),u_dip);
      outColor=c;
    }
  `;

  class ClipperGpuCompositor {
    constructor(canvas){
      this.canvas=canvas;
      this.gl=canvas.getContext('webgl2',{alpha:false,antialias:false,preserveDrawingBuffer:true,premultipliedAlpha:false});
      this.ready=false;this.error='';this.contextLost=false;this._videoWidth=0;this._videoHeight=0;this._targetWidth=0;this._targetHeight=0;
      if(!this.gl){this.error='WebGL2 недоступен';return;}
      canvas.addEventListener('webglcontextlost',event=>{event.preventDefault();this.contextLost=true;this.ready=false;this.error='GPU-контекст потерян; используется совместимый предпросмотр.';});
      canvas.addEventListener('webglcontextrestored',()=>{try{this._init();this.contextLost=false;this.ready=true;this.error='';}catch(error){this.ready=false;this.error=error?.message||String(error);}});
      try{this._init();this.ready=true;}catch(error){this.error=error?.message||String(error);this.ready=false;}
    }
    _shader(type,source){
      const gl=this.gl,shader=gl.createShader(type);gl.shaderSource(shader,source);gl.compileShader(shader);
      if(!gl.getShaderParameter(shader,gl.COMPILE_STATUS)){const message=gl.getShaderInfoLog(shader)||'Shader compile failed';gl.deleteShader(shader);throw new Error(message);}
      return shader;
    }
    _program(fragment){
      const gl=this.gl,program=gl.createProgram();
      gl.attachShader(program,this._shader(gl.VERTEX_SHADER,VERTEX));gl.attachShader(program,this._shader(gl.FRAGMENT_SHADER,fragment));gl.linkProgram(program);
      if(!gl.getProgramParameter(program,gl.LINK_STATUS))throw new Error(gl.getProgramInfoLog(program)||'Program link failed');
      return program;
    }
    _makeTexture(){
      const gl=this.gl,texture=gl.createTexture();gl.bindTexture(gl.TEXTURE_2D,texture);
      gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR);gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MAG_FILTER,gl.LINEAR);
      gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_S,gl.CLAMP_TO_EDGE);gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE);
      return texture;
    }
    _makeFramebuffer(texture){
      const gl=this.gl,framebuffer=gl.createFramebuffer();gl.bindFramebuffer(gl.FRAMEBUFFER,framebuffer);
      gl.framebufferTexture2D(gl.FRAMEBUFFER,gl.COLOR_ATTACHMENT0,gl.TEXTURE_2D,texture,0);
      // Texture storage is allocated on the first render, so completeness is
      // checked only after _ensureTargets attaches allocated images.
      return framebuffer;
    }
    _init(){
      const gl=this.gl;
      this.layerProgram=this._program(LAYER_FRAGMENT);this.maskProgram=this._program(MASK_FRAGMENT);this.copyProgram=this._program(COPY_FRAGMENT);
      this.buffer=gl.createBuffer();gl.bindBuffer(gl.ARRAY_BUFFER,this.buffer);
      gl.bufferData(gl.ARRAY_BUFFER,new Float32Array([-1,-1,1,-1,-1,1,1,1]),gl.STATIC_DRAW);
      this.videoTexture=this._makeTexture();this.blurTexture=this._makeTexture();this.layerTexture=this._makeTexture();this.maskTexture=this._makeTexture();this.compositeTexture=this._makeTexture();
      this.layerFramebuffer=this._makeFramebuffer(this.layerTexture);this.maskFramebuffer=this._makeFramebuffer(this.maskTexture);this.compositeFramebuffer=this._makeFramebuffer(this.compositeTexture);
      gl.bindFramebuffer(gl.FRAMEBUFFER,null);gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL,true);gl.disable(gl.DEPTH_TEST);gl.disable(gl.CULL_FACE);
    }
    _bindQuad(program){
      const gl=this.gl;gl.useProgram(program);gl.bindBuffer(gl.ARRAY_BUFFER,this.buffer);
      const loc=gl.getAttribLocation(program,'a_position');gl.enableVertexAttribArray(loc);gl.vertexAttribPointer(loc,2,gl.FLOAT,false,0,0);
    }
    _texture(texture,unit=0){const gl=this.gl;gl.activeTexture(gl.TEXTURE0+unit);gl.bindTexture(gl.TEXTURE_2D,texture);}
    _ensureTargets(width,height){
      const gl=this.gl;if(this._targetWidth===width&&this._targetHeight===height)return;
      for(const texture of [this.layerTexture,this.maskTexture,this.compositeTexture]){
        gl.bindTexture(gl.TEXTURE_2D,texture);gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA8,width,height,0,gl.RGBA,gl.UNSIGNED_BYTE,null);
      }
      for(const [framebuffer,texture] of [[this.layerFramebuffer,this.layerTexture],[this.maskFramebuffer,this.maskTexture],[this.compositeFramebuffer,this.compositeTexture]]){
        gl.bindFramebuffer(gl.FRAMEBUFFER,framebuffer);gl.framebufferTexture2D(gl.FRAMEBUFFER,gl.COLOR_ATTACHMENT0,gl.TEXTURE_2D,texture,0);
        if(gl.checkFramebufferStatus(gl.FRAMEBUFFER)!==gl.FRAMEBUFFER_COMPLETE)throw new Error('WebGL render target is incomplete');
      }
      gl.bindFramebuffer(gl.FRAMEBUFFER,null);this._targetWidth=width;this._targetHeight=height;
    }
    _uploadVideo(video){
      const gl=this.gl;this._texture(this.videoTexture,0);
      try{
        if(this._videoWidth!==video.videoWidth||this._videoHeight!==video.videoHeight){
          gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,video);
          this._videoWidth=video.videoWidth;this._videoHeight=video.videoHeight;
        }else gl.texSubImage2D(gl.TEXTURE_2D,0,0,0,gl.RGBA,gl.UNSIGNED_BYTE,video);
        return true;
      }catch(_){return false;}
    }
    _setMasks(sourceTexture,targetFramebuffer,masks,width,height,selection=null){
      const gl=this.gl;gl.bindFramebuffer(gl.FRAMEBUFFER,targetFramebuffer);gl.viewport(0,0,width,height);gl.disable(gl.BLEND);
      this._bindQuad(this.maskProgram);this._texture(sourceTexture,0);
      const program=this.maskProgram;gl.uniform1i(gl.getUniformLocation(program,'u_base'),0);gl.uniform2f(gl.getUniformLocation(program,'u_resolution'),width,height);
      const active=(masks||[]).filter(m=>m&&m.enabled!==false).slice(0,MAX_MASKS);
      gl.uniform1i(gl.getUniformLocation(program,'u_maskCount'),active.length);
      const rects=new Float32Array(MAX_MASKS*4),params=new Float32Array(MAX_MASKS*4),colors=new Float32Array(MAX_MASKS*4);
      active.forEach((mask,index)=>{
        const rect=mask.rect||mask;
        rects.set([rect.x,rect.y,rect.w,rect.h],index*4);
        const shape=mask.shape==='ellipse'?1:0,effect=mask.effect==='pixelate'?1:((mask.effect==='solid'||mask.effect==='tint')?2:0);
        params.set([shape,effect,(Number(mask.feather)||0)*Math.min(width,height),Number(mask.strength)||18],index*4);
        const hex=String(mask.color||'#111111').replace('#','');
        colors.set([parseInt(hex.slice(0,2),16)/255,parseInt(hex.slice(2,4),16)/255,parseInt(hex.slice(4,6),16)/255,Number(mask.opacity??1)],index*4);
      });
      gl.uniform4fv(gl.getUniformLocation(program,'u_masks[0]'),rects);
      gl.uniform4fv(gl.getUniformLocation(program,'u_maskParams[0]'),params);
      gl.uniform4fv(gl.getUniformLocation(program,'u_maskColors[0]'),colors);
      gl.uniform1i(gl.getUniformLocation(program,'u_showSelection'),selection?1:0);
      gl.uniform4f(gl.getUniformLocation(program,'u_selection'),selection?.x||0,selection?.y||0,selection?.w||0,selection?.h||0);
      gl.drawArrays(gl.TRIANGLE_STRIP,0,4);
    }
    _applyMaskBatches(sourceTexture,firstFramebuffer,firstTexture,secondFramebuffer,secondTexture,masks,width,height,selection=null){
      const active=(masks||[]).filter(mask=>mask&&mask.enabled!==false);
      if(!active.length){
        if(selection){this._setMasks(sourceTexture,firstFramebuffer,[],width,height,selection);return firstTexture;}
        return sourceTexture;
      }
      let source=sourceTexture,targetFramebuffer=firstFramebuffer,targetTexture=firstTexture;
      for(let offset=0;offset<active.length;offset+=MAX_MASKS){
        const last=offset+MAX_MASKS>=active.length;
        this._setMasks(source,targetFramebuffer,active.slice(offset,offset+MAX_MASKS),width,height,last?selection:null);
        source=targetTexture;
        if(!last){
          if(targetFramebuffer===firstFramebuffer){targetFramebuffer=secondFramebuffer;targetTexture=secondTexture;}
          else{targetFramebuffer=firstFramebuffer;targetTexture=firstTexture;}
        }
      }
      return source;
    }
    _transitionUniforms(layer){
      const gl=this.gl,program=this.copyProgram;
      const kind=({slideleft:1,slideright:2,wipeleft:3,wiperight:4})[layer?.transitionKind]||0;
      gl.uniform1i(gl.getUniformLocation(program,'u_transition'),kind);
      gl.uniform1f(gl.getUniformLocation(program,'u_progress'),Math.max(0,Math.min(1,Number(layer?.transitionProgress??1))));
      gl.uniform1f(gl.getUniformLocation(program,'u_dip'),Math.max(0,Math.min(1,Number(layer?.dip||0))));
      gl.uniform1f(gl.getUniformLocation(program,'u_dipColor'),layer?.dipColor?1:0);
    }
    _copyToCanvas(texture,width,height){
      const gl=this.gl;gl.bindFramebuffer(gl.FRAMEBUFFER,null);gl.viewport(0,0,width,height);gl.disable(gl.BLEND);
      this._bindQuad(this.copyProgram);this._texture(texture,0);gl.uniform1i(gl.getUniformLocation(this.copyProgram,'u_image'),0);this._transitionUniforms(null);
      gl.drawArrays(gl.TRIANGLE_STRIP,0,4);
    }
    render(video,options={}){
      return this.renderComposite([{video,framing:options.framing||'contain',mirror:options.mirror,scale:options.scale,offsetX:options.offsetX,offsetY:options.offsetY,
        opacity:1,masks:options.masks||[],selection:options.selection,drawBackground:true}],
        {width:options.width||720,height:options.height||1280,background:options.background||'#080a10'});
    }
    renderComposite(layers,options={}){
      if(!this.ready)return false;
      const gl=this.gl,width=options.width||720,height=options.height||1280;
      if(this.canvas.width!==width||this.canvas.height!==height){this.canvas.width=width;this.canvas.height=height;}
      try{this._ensureTargets(width,height);}catch(error){this.error=error.message;return false;}
      const bg=String(options.background||'#080a10').replace('#','');
      const bgColor=[parseInt(bg.slice(0,2),16)/255,parseInt(bg.slice(2,4),16)/255,parseInt(bg.slice(4,6),16)/255,1];
      gl.bindFramebuffer(gl.FRAMEBUFFER,this.compositeFramebuffer);gl.viewport(0,0,width,height);gl.disable(gl.BLEND);
      gl.clearColor(...bgColor);gl.clear(gl.COLOR_BUFFER_BIT);
      let layerCount=0;
      for(const layer of (layers||[])){
        const video=layer?.video;if(!video||video.readyState<2||!video.videoWidth||!video.videoHeight)continue;
        if(!this._uploadVideo(video))continue;
        gl.bindFramebuffer(gl.FRAMEBUFFER,this.layerFramebuffer);gl.viewport(0,0,width,height);gl.disable(gl.BLEND);
        gl.clearColor(0,0,0,0);gl.clear(gl.COLOR_BUFFER_BIT);this._bindQuad(this.layerProgram);this._texture(this.videoTexture,0);
        const program=this.layerProgram,framing=layer.framing||'contain';
        gl.uniform1i(gl.getUniformLocation(program,'u_video'),0);gl.uniform2f(gl.getUniformLocation(program,'u_videoSize'),video.videoWidth,video.videoHeight);
        gl.uniform2f(gl.getUniformLocation(program,'u_outputSize'),width,height);
        const mode=framing==='crop'?1:(framing==='blur_background'?2:0);
        gl.uniform1i(gl.getUniformLocation(program,'u_mode'),mode);gl.uniform1f(gl.getUniformLocation(program,'u_scale'),Number(layer.scale)||1);
        gl.uniform2f(gl.getUniformLocation(program,'u_offset'),Number(layer.offsetX)||0,Number(layer.offsetY)||0);
        gl.uniform1i(gl.getUniformLocation(program,'u_mirror'),layer.mirror?1:0);
        gl.uniform1f(gl.getUniformLocation(program,'u_opacity'),Math.max(0,Math.min(1,Number(layer.opacity??1))));
        gl.uniform1f(gl.getUniformLocation(program,'u_bgBlur'),Number(options.bgBlur)||8);
        const bgEnabled=mode===2&&layer.drawBackground!==false;
        gl.uniform1i(gl.getUniformLocation(program,'u_drawBackground'),bgEnabled);
        if(bgEnabled){
          const c=this.blurCanvas||(this.blurCanvas=document.createElement('canvas'));
          const ratio=160/Math.max(width,height),cw=Math.max(2,Math.round(width*ratio)),ch=Math.max(2,Math.round(height*ratio));
          if(c.width!==cw||c.height!==ch){c.width=cw;c.height=ch;}
          const ctx=c.getContext('2d'),fit=Math.max(cw/video.videoWidth,ch/video.videoHeight)*1.24;
          const dw=video.videoWidth*fit,dh=video.videoHeight*fit;
          ctx.save();ctx.fillStyle='#141414';ctx.fillRect(0,0,cw,ch);
          ctx.translate(cw/2,ch/2);if(layer.mirror)ctx.scale(-1,1);
          ctx.filter='blur(7px) brightness(.76) saturate(.82)';ctx.drawImage(video,-dw/2,-dh/2,dw,dh);ctx.restore();
          this._texture(this.blurTexture,1);gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,c);
        }else this._texture(this.videoTexture,1);
        gl.uniform1i(gl.getUniformLocation(program,'u_blurred'),1);
        gl.drawArrays(gl.TRIANGLE_STRIP,0,4);
        const layerMasks=(layer.masks||[]).filter(m=>m&&m.enabled!==false);
        const layerSource=this._applyMaskBatches(this.layerTexture,this.maskFramebuffer,this.maskTexture,
          this.layerFramebuffer,this.layerTexture,layerMasks,width,height,layer.selection||null);
        gl.bindFramebuffer(gl.FRAMEBUFFER,this.compositeFramebuffer);gl.viewport(0,0,width,height);gl.enable(gl.BLEND);
        gl.blendFuncSeparate(gl.SRC_ALPHA,gl.ONE_MINUS_SRC_ALPHA,gl.ONE,gl.ONE_MINUS_SRC_ALPHA);
        this._bindQuad(this.copyProgram);this._texture(layerSource,0);gl.uniform1i(gl.getUniformLocation(this.copyProgram,'u_image'),0);this._transitionUniforms(layer);
        gl.drawArrays(gl.TRIANGLE_STRIP,0,4);gl.disable(gl.BLEND);layerCount++;
      }
      const globalMasks=(options.globalMasks||[]).filter(m=>m&&m.enabled!==false);
      const finalTexture=this._applyMaskBatches(this.compositeTexture,this.maskFramebuffer,this.maskTexture,
        this.compositeFramebuffer,this.compositeTexture,globalMasks,width,height,options.selection||null);
      this._copyToCanvas(finalTexture,width,height);
      this.lastLayerCount=layerCount;this.lastError=gl.getError();
      return this.lastError===gl.NO_ERROR;
    }
    destroy(){
      if(!this.gl)return;const gl=this.gl;
      for(const item of [this.videoTexture,this.blurTexture,this.layerTexture,this.maskTexture,this.compositeTexture])if(item)gl.deleteTexture(item);
      for(const item of [this.layerFramebuffer,this.maskFramebuffer,this.compositeFramebuffer])if(item)gl.deleteFramebuffer(item);
      for(const item of [this.layerProgram,this.maskProgram,this.copyProgram])if(item)gl.deleteProgram(item);
      if(this.buffer)gl.deleteBuffer(this.buffer);this.ready=false;
    }
  }
  window.ClipperGpuCompositor=ClipperGpuCompositor;
})();
