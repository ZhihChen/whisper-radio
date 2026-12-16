/* A renderer adapter only; no Agent logic or server loop. */
export async function create(canvas,asset,audioLevel){
  const renderer=new PIXI.Application({view:canvas,width:innerWidth,height:innerHeight,backgroundAlpha:0,resolution:Math.min(devicePixelRatio||1,2),autoDensity:true,antialias:true});
  renderer.ticker.maxFPS=30;
  let avatar,animationTimer,lips=0;
  try{avatar=await PIXI.live2d.Live2DModel.from(asset.url,{autoInteract:false});renderer.stage.addChild(avatar);}
  catch(e){renderer.destroy(false,{children:true,texture:true,baseTexture:true});throw e;}
  const core=avatar.internalModel.coreModel;
  const mouth=asset.mouthIds?.length?asset.mouthIds:['ParamMouthOpenY'];
  avatar.internalModel.on('beforeModelUpdate',()=>{lips=audioLevel()||lips*.7;for(const id of mouth)if(lips>.005)core.setParameterValueById(id,lips);});
  const groups=avatar.internalModel.motionManager.definitions;
  const expressionDefinitions=avatar.internalModel.motionManager.expressionManager?.definitions||[];
  return {
    type:'live2d',native:avatar,renderer,
    info:{motions:Object.fromEntries(Object.entries(groups).filter(([,v])=>v.length).map(([k,v])=>[k,v.length])),expressions:expressionDefinitions.map(e=>e.Name||e.name)},
    get running(){return renderer.ticker.started;},
    layout({width,height,mobile,zoom,offset}){
      renderer.renderer.resize(width,height);
      const original=avatar.internalModel.originalHeight||avatar.height/avatar.scale.y;
      const w=avatar.internalModel.originalWidth||avatar.width/avatar.scale.x;
      const scale=Math.min(height*(mobile?.84:.94)/original,width*(mobile?.96:.62)/w);
      avatar.scale.set(scale*zoom);avatar.anchor.set(.5,1);avatar.x=width*(mobile?.5:.32)+offset.x;avatar.y=height*(mobile?.81:.99)+offset.y;
    },
    focus(x,y){avatar.focus(x,y);},
    async action(args){
      renderer.ticker.maxFPS=60;clearTimeout(animationTimer);animationTimer=setTimeout(()=>renderer.ticker.maxFPS=30,8000);
      if(args.kind==='reset'){avatar.internalModel.motionManager.stopAllMotions();avatar.internalModel.motionManager.expressionManager?.resetExpression();return;}
      if(args.kind==='expression'){
        if(!expressionDefinitions.some(e=>(e.Name||e.name)===args.name))throw new Error('这套模型没有这个表情：'+args.name);
        if(await avatar.expression(args.name)===false)throw new Error('表情没有应用');return;
      }
      if(args.kind==='motion'||args.kind==='emotion'){
        const name=args.name||'Idle';if(!groups[name]?.length)throw new Error('这套模型没有这个动作组：'+name);
        const index=args.index===undefined?Math.floor(Math.random()*groups[name].length):args.index;
        if(index<0||index>=groups[name].length)throw new Error('这套模型没有这个动作');
        avatar.internalModel.motionManager.stopAllMotions();
        if(await avatar.motion(name,index,3)===false)throw new Error('动作没有开始播放');return {index};
      }
      throw new Error('不支持这个呈现动作');
    },
    touch(){const name=['happy','TapBody','Tap','Idle'].find(k=>groups[k]?.length)||Object.keys(groups).find(k=>groups[k]?.length);if(name)return this.action({kind:'motion',name});const expression=expressionDefinitions[0];if(expression)return this.action({kind:'expression',name:expression.Name||expression.name});},
    pause(){renderer.stop();},resume(){renderer.start();},
    destroy(){clearTimeout(animationTimer);renderer.destroy(false,{children:true,texture:true,baseTexture:true});}
  };
}
