let ticks=0
Object.defineProperty(performance,'now',{value:()=>++ticks/1000})
Object.defineProperty(performance,'timeOrigin',{value:1800000000000})
Date.now=()=>Math.floor(1800000000000+ticks/1000)
