"use client";
import {useEffect,useState} from "react";
import {parseScannerFailure,ScannerErrorList} from "../lib/scanner-errors.cjs";
const API=process.env.NEXT_PUBLIC_API_URL||"http://127.0.0.1:8000";
function apiHeaders(extra:Record<string,string>={}):Record<string,string>{
 const headers={...extra};
 if(typeof window!=="undefined"){
  const token=window.localStorage.getItem("toro-bravo-access-token");
  if(token)headers.Authorization=`Bearer ${token}`;
 }
 return headers;
}
const FRONTEND_BUILD_COMMIT=(process.env.NEXT_PUBLIC_RENDER_GIT_COMMIT||"unknown").slice(0,7);
const FRONTEND_BUILD_DATE=process.env.NEXT_PUBLIC_BUILD_DATE||"unknown";
const configuredHealthWindow=Number(process.env.NEXT_PUBLIC_HEALTH_STARTUP_TIMEOUT_MS??"90000");
const HEALTH_STARTUP_TIMEOUT_MS=Number.isFinite(configuredHealthWindow)&&configuredHealthWindow>0?configuredHealthWindow:90000;
const HEALTH_RETRY_INTERVAL_MS=3000;
const HEALTH_REQUEST_TIMEOUT_MS=12000;
type Row={symbol:string;name:string;currency:string;price:number;change_pct:number|null;score:number;coverage:number;classification:string;decision:string;horizon:string;provider:string;blockers:string[];factors:Record<string,number>};
type CryptoBacktest={symbol:string;provider:string;period:{start:string;end:string;calendar_days:number;candles_1h:number};metrics:{trades:number;winning_trades:number;losing_trades:number;win_rate_pct:number;net_pnl:number;net_return_pct:number;annualized_return_pct:number|null;profit_factor:number|null;expectancy_per_trade:number;average_r_multiple:number;max_drawdown_realized_pct:number;ending_equity:number;buy_and_hold_return_pct:number};trades:Array<{side:string;entry_time:number;exit_time:number;entry_price:number;exit_price:number;quantity:number;net_pnl:number;r_multiple:number;exit_reason:string}>;data_coverage_pct:Record<string,number>;assumptions:Record<string,any>;notice:string};
type CryptoValidation={
 symbol:string;provider:string;execution_mode:string;
 initial_reference_window:{start:string;end:string;metrics:{trades:number;net_return_pct:number;profit_factor:number|null;max_drawdown_realized_pct:number}};
 out_of_sample:{fold_count:number;tested_days:number;unallocated_tail_days:number;metrics:{trades:number;winning_trades:number;losing_trades:number;win_rate_pct:number;net_pnl:number;net_return_pct:number;profit_factor:number|null;expectancy_per_trade:number;average_trade_return_pct:number;max_drawdown_realized_pct:number;ending_equity:number};folds:Array<{fold:number;test_start:string;test_end:string;test_days:number;metrics:{trades:number;win_rate_pct:number;net_return_pct:number;profit_factor:number|null;max_drawdown_realized_pct:number}} >};
 monte_carlo:{status:string;sample_size:number;minimum_sample_size:number;simulations:number;ending_equity_percentiles?:{p05:number;p25:number;p50:number;p75:number;p95:number};max_drawdown_percentiles?:{p50:number;p75:number;p95:number};probability_of_negative_return_pct?:number;probability_max_drawdown_over_10_pct?:number;probability_max_drawdown_over_20_pct?:number;notice?:string};
 data_coverage_pct:Record<string,number>;data_coverage_scope:string;notice:string
};
type CryptoSignal={symbol:string;market_pair:string;signal:"LONG"|"SHORT"|"WAIT";signal_quality:number;conditions_passed:number;conditions_total:number;entry_price?:number;stop_loss?:number;take_profit_1?:number;take_profit_2?:number;position_units?:number;notional_value?:number;estimated_risk?:number;risk_budget?:number;provider:string;currency:string;market_timestamp:string;daily_bias:string;four_hour_bias:string;entry_checks:Record<string,boolean>;reasons:string[];blockers:string[];note:string;exit_plan:string[]};
export default function Home(){
 const [rows,setRows]=useState<Row[]>([]),[errors,setErrors]=useState<any[]>([]),[loading,setLoading]=useState(false);
 const [horizon,setHorizon]=useState("MEDIUM"),[market,setMarket]=useState("ALL"),[health,setHealth]=useState("INICIANDO"),[marketStatus,setMarketStatus]=useState("DEGRADADO"),[healthMessage,setHealthMessage]=useState("Servicio iniciando…"),[providerHealth,setProviderHealth]=useState<Record<string,any>>({}),[paperEnabled,setPaperEnabled]=useState(false),[apiBuild,setApiBuild]=useState<{commit:string;built_at:string}|null>(null);
 const [scannerStatus,setScannerStatus]=useState("INICIANDO"),[scannerMessage,setScannerMessage]=useState("Preparando consulta de mercado…"),[lastDataTimestamp,setLastDataTimestamp]=useState<string|null>(null),[accountError,setAccountError]=useState("");
 const [account,setAccount]=useState<any>(null),[symbol,setSymbol]=useState("AAPL"),[qty,setQty]=useState("1"),[side,setSide]=useState("BUY"),[notice,setNotice]=useState("");
 const [fundAmount,setFundAmount]=useState("10000"),[fundCurrency,setFundCurrency]=useState("MXN");
 const [cryptoSymbol,setCryptoSymbol]=useState("BTC-USD"),[cryptoCapital,setCryptoCapital]=useState("10000"),[cryptoRisk,setCryptoRisk]=useState("1");
 const [cryptoLoading,setCryptoLoading]=useState(false),[cryptoResult,setCryptoResult]=useState<CryptoSignal|null>(null),[cryptoError,setCryptoError]=useState("");
 const [backtestDays,setBacktestDays]=useState("365"),[backtestCapital,setBacktestCapital]=useState("10000"),[backtestRisk,setBacktestRisk]=useState("1"),[backtestFee,setBacktestFee]=useState("0.1"),[backtestSlippage,setBacktestSlippage]=useState("5");
 const [backtestLoading,setBacktestLoading]=useState(false),[backtestResult,setBacktestResult]=useState<CryptoBacktest|null>(null),[backtestError,setBacktestError]=useState("");
 const [validationDays,setValidationDays]=useState("1095"),[validationInitialDays,setValidationInitialDays]=useState("365"),[validationTestDays,setValidationTestDays]=useState("90");
 const [validationLoading,setValidationLoading]=useState(false),[validationResult,setValidationResult]=useState<CryptoValidation|null>(null),[validationError,setValidationError]=useState("");

 async function fetchJson(url:string,timeoutMs:number=10000){
  const controller=new AbortController();
  const timer=window.setTimeout(()=>controller.abort(),timeoutMs);
  try{
   const response=await fetch(url,{signal:controller.signal,headers:apiHeaders()});
   let data:any={};
   try{data=await response.json()}catch{throw new Error(`La API respondió con contenido no JSON (HTTP ${response.status}).`)}
   return {response,data};
  }finally{window.clearTimeout(timer)}
 }
 async function refreshHealth(){
  setHealth("INICIANDO");
  setHealthMessage(`Servicio iniciando… esperando respuesta (máximo ${Math.ceil(HEALTH_STARTUP_TIMEOUT_MS/1000)} s).`);
  const deadline=Date.now()+HEALTH_STARTUP_TIMEOUT_MS;
  let lastError="No se recibió respuesta de la API.";
  while(Date.now()<deadline){
   const remaining=deadline-Date.now();
   try{
    const {response,data}=await fetchJson(API+"/health",Math.min(HEALTH_REQUEST_TIMEOUT_MS,remaining));
    if(!response.ok)throw new Error(`Health respondió HTTP ${response.status}.`);
    const apiStatus=data.api?.status||"OK";
    const market=data.market?.status||"DEGRADADO";
    setApiBuild(data.api?.build||null);
    setHealth(apiStatus==="OK"?"OK":"CAIDO");
    setMarketStatus(market);
    setProviderHealth(data.market?.providers||{});
    setPaperEnabled(Boolean(data.paper_trading_enabled??data.api?.paper_trading_enabled));
    setHealthMessage(`API ${apiStatus} · Mercado ${market}. El estado de mercado se basa en el último dato verificado.`);
    return;
   }catch(e:any){
    lastError=e?.name==="AbortError"?"Tiempo de espera agotado al despertar el servicio.":(e.message||"Error de conexión.");
    const waitMs=Math.min(HEALTH_RETRY_INTERVAL_MS,Math.max(0,deadline-Date.now()));
    if(waitMs>0){
     setHealthMessage(`INICIANDO: Render puede estar despertando el servicio. Reintento automático; ${Math.ceil((deadline-Date.now())/1000)} s restantes.`);
     await new Promise(resolve=>window.setTimeout(resolve,waitMs));
    }
   }
  }
  setHealth("CAIDO");setMarketStatus("DEGRADADO");
  setHealthMessage(`API CAÍDA: no hubo respuesta dentro de la ventana de ${Math.ceil(HEALTH_STARTUP_TIMEOUT_MS/1000)} s. ${lastError}`);
 }
 async function refreshMarketHealth(){
  try{
   const {response,data}=await fetchJson(API+"/health/market",8000);
   if(response.ok){
    const status=data.status||"DEGRADADO";
    setMarketStatus(status);
    setProviderHealth(data.providers||{});
    setHealthMessage(`API ${health==="INICIANDO"?"conectada":health} · Mercado ${status}. Se muestran los últimos datos y errores observados.`);
   }
  }catch{/* The main health retry owns API connectivity errors. */}
 }
 async function refreshScanner(){
  setLoading(true);setScannerStatus("INICIANDO");setScannerMessage("Consultando proveedores de mercado…");setRows([]);setErrors([]);setLastDataTimestamp(null);
  try{
   const query=`${API}/scan?horizon=${horizon}${market==="ALL"?"":"&asset_class="+market}`;
   const {response,data}=await fetchJson(query,165000);
   if(!response.ok){
    const failure=parseScannerFailure(response.status,data);
    setRows([]);setErrors(failure.errors);
    setScannerStatus(failure.status);
    setScannerMessage(failure.message);
    return;
   }
   setRows(data.items||[]);setErrors(data.errors||[]);
   setScannerStatus(data.status||"COMPLETO");setScannerMessage(data.message||"Escaneo recibido.");
   setLastDataTimestamp(data.last_data_timestamp||null);
  }catch(e:any){
   setRows([]);setErrors([]);setScannerStatus("PROVEEDOR_NO_DISPONIBLE");
   const msg=e?.name==="AbortError"?"El scanner superó el tiempo máximo de espera.":(e.message||"No fue posible conectar con los proveedores.");
   setScannerMessage(`Proveedor no disponible: ${msg}`);
  }finally{setLoading(false)}
 }
 async function refreshAccount(){
  try{
   const {response,data}=await fetchJson(API+"/paper/account",12000);
   if(!response.ok)throw new Error(data.detail||`HTTP ${response.status}`);
   setAccount(data);setAccountError("");
  }catch(e:any){
   setAccount(null);setAccountError(e.message||"No fue posible consultar el ledger.");
  }
 }
 async function load(){
  setNotice("");
  await Promise.allSettled([refreshHealth(),refreshScanner(),refreshAccount()]);
  await refreshMarketHealth();
 }
 useEffect(()=>{void load()},[horizon,market]);
 async function analyzeCrypto(){
  setCryptoLoading(true);setCryptoError("");setCryptoResult(null);
  const capital=Number(cryptoCapital),risk=Number(cryptoRisk);
  if(!Number.isFinite(capital)||capital<=0){setCryptoError("Ingresa un capital de referencia positivo en USDT.");setCryptoLoading(false);return;}
  if(!Number.isFinite(risk)||risk<0.1||risk>2){setCryptoError("El riesgo debe estar entre 0.1% y 2.0%.");setCryptoLoading(false);return;}
  try{
   const query=new URLSearchParams({capital:String(capital),risk_pct:String(risk)});
   const response=await fetch(`${API}/crypto/signal/${encodeURIComponent(cryptoSymbol)}?${query.toString()}`,{headers:apiHeaders()});
   const data=await response.json();if(!response.ok)throw new Error(data.detail||"No fue posible calcular la señal");
   setCryptoResult(data);
  }catch(e:any){setCryptoError(e.message||"No fue posible obtener la señal");}
  finally{setCryptoLoading(false);}
 }
 async function runBacktest(){
  setBacktestLoading(true);setBacktestError("");setBacktestResult(null);
  const capital=Number(backtestCapital),risk=Number(backtestRisk),fee=Number(backtestFee),slippage=Number(backtestSlippage);
  if(!Number.isFinite(capital)||capital<=0){setBacktestError("El capital debe ser positivo.");setBacktestLoading(false);return;}
  if(!Number.isFinite(risk)||risk<0.1||risk>2){setBacktestError("El riesgo debe estar entre 0.1% y 2.0%.");setBacktestLoading(false);return;}
  if(!Number.isFinite(fee)||fee<0||fee>1){setBacktestError("La comisión por lado debe estar entre 0% y 1%.");setBacktestLoading(false);return;}
  if(!Number.isFinite(slippage)||slippage<0||slippage>100){setBacktestError("El slippage debe estar entre 0 y 100 puntos base.");setBacktestLoading(false);return;}
  try{
   const query=new URLSearchParams({days:backtestDays,capital:String(capital),risk_pct:String(risk),fee_pct:String(fee),slippage_bps:String(slippage)});
   const response=await fetch(`${API}/crypto/backtest/${encodeURIComponent(cryptoSymbol)}?${query.toString()}`,{headers:apiHeaders()});
   const data=await response.json();if(!response.ok)throw new Error(data.detail||"No fue posible completar el backtest");
   setBacktestResult(data);
  }catch(e:any){setBacktestError(e.message||"Error ejecutando el backtest");}
  finally{setBacktestLoading(false);}
 }
 async function runValidation(){
  setValidationLoading(true);setValidationError("");setValidationResult(null);
  const capital=Number(backtestCapital),risk=Number(backtestRisk),fee=Number(backtestFee),slippage=Number(backtestSlippage);
  const initialDays=Number(validationInitialDays),testDays=Number(validationTestDays),totalDays=Number(validationDays);
  if(!Number.isFinite(capital)||capital<=0){setValidationError("El capital debe ser positivo.");setValidationLoading(false);return;}
  if(!Number.isFinite(risk)||risk<0.1||risk>2){setValidationError("El riesgo debe estar entre 0.1% y 2.0%.");setValidationLoading(false);return;}
  if(!Number.isFinite(fee)||fee<0||fee>1){setValidationError("La comisión por lado debe estar entre 0% y 1%.");setValidationLoading(false);return;}
  if(!Number.isFinite(slippage)||slippage<0||slippage>100){setValidationError("El slippage debe estar entre 0 y 100 puntos base.");setValidationLoading(false);return;}
  if(totalDays<initialDays+testDays){setValidationError("El periodo total debe cubrir la ventana inicial y al menos una ventana de prueba.");setValidationLoading(false);return;}
  try{
   const query=new URLSearchParams({days:String(totalDays),initial_window_days:String(initialDays),test_window_days:String(testDays),capital:String(capital),risk_pct:String(risk),fee_pct:String(fee),slippage_bps:String(slippage),simulations:"1000",block_size:"3"});
   const response=await fetch(`${API}/crypto/validation/${encodeURIComponent(cryptoSymbol)}?${query.toString()}`,{headers:apiHeaders()});
   const data=await response.json();if(!response.ok)throw new Error(data.detail||"No fue posible completar la validación");
   setValidationResult(data);
  }catch(e:any){setValidationError(e.message||"Error ejecutando walk-forward y Monte Carlo");}
  finally{setValidationLoading(false);}
 }
 async function order(){
  if(!paperEnabled){setNotice("Paper trading está deshabilitado en la demo pública. Ejecuta localmente o espera la integración de cuentas seguras.");return;}
  setNotice("Validando precio y riesgo...");
  try{
   const r=await fetch(API+"/paper/orders",{method:"POST",headers:apiHeaders({"Content-Type":"application/json"}),body:JSON.stringify({symbol,side,quantity:Number(qty),note:"Orden paper desde dashboard"})});
   const d=await r.json();if(!r.ok)throw new Error(d.detail||"Orden rechazada");
   await refreshAccount();
   setNotice(`Orden simulada ${d.order.side} ${d.order.quantity} ${d.order.symbol} a ${d.order.reference_price} ${d.order.currency}`);
  }catch(e:any){setNotice(e.message)}
 }
 async function addCapital(){
  if(!paperEnabled){setNotice("Paper trading continúa deshabilitado en Render.");return;}
  const amount=Number(fundAmount);
  if(!Number.isFinite(amount)||amount<=0){setNotice("El capital simulado debe ser mayor que cero.");return;}
  setNotice("Registrando capital simulado...");
  try{
   const response=await fetch(API+"/paper/account/capital",{method:"POST",headers:apiHeaders({"Content-Type":"application/json"}),body:JSON.stringify({amount,currency:fundCurrency,note:"Capital simulado añadido desde TORO BRAVO"})});
   const data=await response.json();
   if(!response.ok)throw new Error(data.detail||"No se pudo registrar el capital");
   setAccount(data);setAccountError("");
   setNotice(`Capital simulado añadido: ${amount.toLocaleString("es-MX")} ${fundCurrency}. No se realizó conversión de divisa.`);
  }catch(e:any){setNotice(e.message||"No se pudo registrar el capital");}
 }
 return <main className="app">
  <aside className="sidebar"><div className="logo">TORO <b>BRAVO</b></div><div className="tag">INVESTMENT INTELLIGENCE</div>
   {["Dashboard","Opportunity Scanner","Fundamental Research","Technical Analysis","Quant Lab","Paper Trading","Portfolio Risk","Market Intelligence"].map((x,i)=><div className={"nav "+(!i?"active":"")} key={x}>{x}</div>)}
   <div className="foot">VERSION 1.0 · PAPER ONLY</div>
  </aside>
  <section className="main">
   <header><div><div className="eyebrow">CENTRO DE INVESTIGACIÓN</div><h1>Panel de oportunidades</h1><p>Estados Unidos · ETFs · México · Criptoactivos</p></div><span className="status">{`API ${health==="CAIDO"?"CAÍDA":health} · MERCADO ${marketStatus==="CAIDO"?"CAÍDO":marketStatus}` }</span></header>
   <div className="warning">Paper trading exclusivamente. No existe conexión a broker ni ejecución con dinero real. Los datos dependen de la disponibilidad de Yahoo Finance y de los proveedores públicos de cripto.</div>
   <p className="sub" role="status">{healthMessage}</p>
   <p className="sub">{Object.values(providerHealth).map((provider:any)=>(<span key={provider.provider} style={{marginRight:12}}>{provider.provider}: {provider.status==="CAIDO"?"CAÍDO":provider.status} · último dato {provider.last_valid_data_at?new Date(provider.last_valid_data_at).toLocaleString("es-MX"):"sin dato verificado"}{provider.last_http_status? ` · HTTP ${provider.last_http_status}`:""}{provider.last_error? ` · ${provider.last_error}`:""}</span>))}</p>
   <div className="metrics"><article><small>Mercados cubiertos</small><strong>04</strong><span>USA / ETF / MX / Crypto</span></article><article><small>Activos en universo</small><strong>22</strong><span>Lista inicial configurable</span></article><article><small>Horizontes</small><strong>03</strong><span>Swing / Mediano / Largo</span></article><article><small>Saldo simulado</small><strong>{account?Number(account.cash_ledger).toLocaleString("es-MX",{maximumFractionDigits:0}):"—"}</strong><span>{account?.account_currency||"MXN"} · ledger</span>{accountError&&<span className="down">{accountError}</span>}</article></div>
   <section className="panel">
    <div className="paneltop"><div><h2>Opportunity Scanner</h2><p>Ranking cuantitativo con cobertura y factores disponibles</p></div><button onClick={load} disabled={loading}>{loading?"Actualizando…":"Actualizar scanner"}</button></div>
    <div className="filters"><label>Horizonte<select value={horizon} onChange={e=>setHorizon(e.target.value)}><option value="SWING">Swing trading</option><option value="MEDIUM">Mediano plazo</option><option value="LONG">Largo plazo</option></select></label><label>Mercado<select value={market} onChange={e=>setMarket(e.target.value)}><option value="ALL">Todos</option><option value="US_EQUITY">Acciones USA</option><option value="ETF">ETFs</option><option value="MX_EQUITY">Acciones México</option><option value="CRYPTO">Cripto</option></select></label></div>
    {notice&&<div className="notice">{notice}</div>}
    <div className="notice" role="status"><b>Estado del escáner: {scannerStatus}</b> — {scannerMessage}{lastDataTimestamp&&<span> · Último dato: {new Date(lastDataTimestamp).toLocaleString("es-MX")}</span>}</div>
    <div className="tablewrap"><table><thead><tr><th>Activo</th><th>Fuente</th><th>Precio</th><th>Variación</th><th>Score</th><th>Cobertura</th><th>Clasificación</th><th>Decisión</th></tr></thead><tbody>
    {rows.map(x=><tr key={x.symbol}><td><b>{x.symbol}</b><small>{x.name}</small></td><td><small>{x.provider}</small></td><td>{x.price.toFixed(2)} {x.currency}</td><td className={(x.change_pct||0)>=0?"up":"down"}>{x.change_pct==null?"—":x.change_pct.toFixed(2)+"%"}</td><td><b>{x.score.toFixed(1)}</b></td><td>{x.coverage.toFixed(0)}%</td><td>{x.classification}</td><td><span className={x.decision==="REVISAR"?"review":"blocked"}>{x.decision}</span></td></tr>)}
    {!rows.length&&<tr><td colSpan={8}>{loading?"Consultando proveedores…":scannerStatus==="SIN_OPORTUNIDADES"?"Los datos están disponibles, pero ningún activo supera los criterios de revisión.":scannerMessage}</td></tr>}
    </tbody></table></div>
    {errors.length>0&&<ScannerErrorList errors={errors}/>}
   </section>

   <section className="panel crypto-signal-panel">
    <div className="paneltop"><div><div className="eyebrow">CRYPTO SIGNAL ENGINE</div><h2>Crypto Signal Lab</h2><p>Contexto diario + 4H · entrada 1H · LONG / SHORT / WAIT</p></div><button onClick={analyzeCrypto} disabled={cryptoLoading}>{cryptoLoading?"Analizando…":"Analizar señal"}</button></div>
    <div className="crypto-controls">
     <label>Criptoactivo<select value={cryptoSymbol} onChange={e=>setCryptoSymbol(e.target.value)}><option value="BTC-USD">Bitcoin · BTC</option><option value="ETH-USD">Ethereum · ETH</option><option value="SOL-USD">Solana · SOL</option><option value="XRP-USD">XRP</option></select></label>
     <label>Capital de referencia (USDT)<input type="number" min="1" step="any" value={cryptoCapital} onChange={e=>setCryptoCapital(e.target.value)}/></label>
     <label>Riesgo presupuestado (%)<input type="number" min="0.1" max="2" step="0.1" value={cryptoRisk} onChange={e=>setCryptoRisk(e.target.value)}/></label>
    </div>
    {cryptoError&&<div className="notice">{cryptoError}</div>}
    {cryptoResult&&<div className="crypto-result">
     <div className="signal-summary">
      <div className={`signal-badge ${cryptoResult.signal.toLowerCase()}`}><small>SEÑAL</small><strong>{cryptoResult.signal}</strong></div>
      <div className="signal-quality"><span>Confluencia de reglas</span><strong>{cryptoResult.signal_quality.toFixed(0)} / 100</strong><small>{cryptoResult.conditions_passed} de {cryptoResult.conditions_total} condiciones cumplidas · no es probabilidad</small></div>
      <div className="signal-regime"><span>Régimen diario</span><b>{cryptoResult.daily_bias}</b><span>Régimen 4H</span><b>{cryptoResult.four_hour_bias}</b></div>
     </div>
     {cryptoResult.signal!=="WAIT"&&<div className="signal-levels">
      <div><small>ENTRADA REFERENCIA</small><strong>{cryptoResult.entry_price?.toLocaleString("en-US",{maximumFractionDigits:6})}</strong></div>
      <div><small>STOP LOSS</small><strong className="down">{cryptoResult.stop_loss?.toLocaleString("en-US",{maximumFractionDigits:6})}</strong></div>
      <div><small>OBJETIVO TP1 · 1R</small><strong className="up">{cryptoResult.take_profit_1?.toLocaleString("en-US",{maximumFractionDigits:6})}</strong></div>
      <div><small>OBJETIVO TP2 · 2R</small><strong className="up">{cryptoResult.take_profit_2?.toLocaleString("en-US",{maximumFractionDigits:6})}</strong></div>
      <div><small>UNIDADES TEÓRICAS</small><strong>{cryptoResult.position_units?.toLocaleString("en-US",{maximumFractionDigits:6})}</strong></div>
     </div>}
     <div className="signal-checks">
      <div><h3>Validación de entrada</h3>{Object.entries(cryptoResult.entry_checks).map(([name,passed])=><div className="signal-check" key={name}><span className={passed?"check-pass":"check-fail"}>{passed?"✓":"×"}</span><span>{name}</span></div>)}</div>
      <div><h3>Gestión de salida</h3>{cryptoResult.exit_plan.map((line,i)=><div className="signal-check" key={i}><span className="check-step">{i+1}</span><span>{line}</span></div>)}</div>
     </div>
     <p className="signal-note">{cryptoResult.note}</p>
     <div className="signal-meta">{cryptoResult.market_pair} · {cryptoResult.currency} · {cryptoResult.provider} · Vela 1H: {new Date(cryptoResult.market_timestamp).toLocaleString()}</div>
    </div>}
    {!cryptoResult&&!cryptoError&&<p className="sub">Selecciona un activo y ejecuta el análisis. La señal no abre operaciones.</p>}
   </section>

   <section className="panel backtest-panel">
    <div className="paneltop"><div><div className="eyebrow">STRATEGY VALIDATION</div><h2>Crypto Backtest Lab</h2><p>Prueba histórica con entrada en la siguiente apertura, comisiones y slippage</p></div><button onClick={runBacktest} disabled={backtestLoading}>{backtestLoading?"Descargando y probando…":"Ejecutar backtest"}</button></div>
    <div className="backtest-controls">
     <label>Periodo histórico<select value={backtestDays} onChange={e=>setBacktestDays(e.target.value)}><option value="180">6 meses</option><option value="365">1 año</option><option value="730">2 años</option><option value="1095">3 años</option></select></label>
     <label>Capital inicial (USDT)<input type="number" min="1" step="any" value={backtestCapital} onChange={e=>setBacktestCapital(e.target.value)}/></label>
     <label>Riesgo por operación (%)<input type="number" min="0.1" max="2" step="0.1" value={backtestRisk} onChange={e=>setBacktestRisk(e.target.value)}/></label>
     <label>Comisión por lado (%)<input type="number" min="0" max="1" step="0.01" value={backtestFee} onChange={e=>setBacktestFee(e.target.value)}/></label>
     <label>Slippage por lado (bps)<input type="number" min="0" max="100" step="1" value={backtestSlippage} onChange={e=>setBacktestSlippage(e.target.value)}/></label>
    </div>
    <p className="sub">Activo tomado del Crypto Signal Lab: {cryptoSymbol}. El histórico se descarga de un solo proveedor para las tres temporalidades.</p>
    {backtestError&&<div className="notice">{backtestError}</div>}
    {backtestResult&&<div className="backtest-result">
     <div className="backtest-metrics">
      <article><small>Operaciones</small><strong>{backtestResult.metrics.trades}</strong><span>{backtestResult.metrics.winning_trades} ganadoras · {backtestResult.metrics.losing_trades} perdedoras</span></article>
      <article><small>Win rate</small><strong>{backtestResult.metrics.win_rate_pct.toFixed(2)}%</strong><span>Sobre operaciones cerradas</span></article>
      <article><small>Retorno neto</small><strong className={backtestResult.metrics.net_return_pct>=0?"up":"down"}>{backtestResult.metrics.net_return_pct.toFixed(2)}%</strong><span>{backtestResult.metrics.net_pnl.toLocaleString("en-US",{maximumFractionDigits:2})} USDT</span></article>
      <article><small>Profit Factor</small><strong>{backtestResult.metrics.profit_factor==null?"—":backtestResult.metrics.profit_factor.toFixed(2)}</strong><span>Ganancias brutas / pérdidas brutas</span></article>
      <article><small>Máx. drawdown realizado</small><strong className="down">{backtestResult.metrics.max_drawdown_realized_pct.toFixed(2)}%</strong><span>Con capital realizado</span></article>
      <article><small>Expectativa / trade</small><strong>{backtestResult.metrics.expectancy_per_trade.toFixed(2)}</strong><span>USDT netos por operación</span></article>
      <article><small>Capital final</small><strong>{backtestResult.metrics.ending_equity.toLocaleString("en-US",{maximumFractionDigits:2})}</strong><span>USDT</span></article>
      <article><small>Buy & Hold</small><strong className={backtestResult.metrics.buy_and_hold_return_pct>=0?"up":"down"}>{backtestResult.metrics.buy_and_hold_return_pct.toFixed(2)}%</strong><span>Referencia sin costes</span></article>
     </div>
     <div className="backtest-data"><b>Fuente:</b> {backtestResult.provider} · <b>Periodo:</b> {backtestResult.period.calendar_days.toFixed(0)} días · <b>Velas 1H:</b> {backtestResult.period.candles_1h.toLocaleString()} · <b>Cobertura (incluye calentamiento EMA200):</b> {Object.entries(backtestResult.data_coverage_pct).map(([tf,pct])=>tf+" "+pct+"%").join(" · ")}</div>
     <div className="tablewrap"><table><thead><tr><th>Lado</th><th>Entrada</th><th>Salida</th><th>Precio entrada</th><th>Precio salida</th><th>P/L neto</th><th>R</th><th>Motivo salida</th></tr></thead><tbody>
      {backtestResult.trades.slice(-12).reverse().map((t,i)=><tr key={t.entry_time+"-"+i}><td><span className={t.side==="LONG"?"review":"blocked"}>{t.side}</span></td><td>{new Date(t.entry_time).toLocaleString()}</td><td>{new Date(t.exit_time).toLocaleString()}</td><td>{t.entry_price.toLocaleString("en-US",{maximumFractionDigits:5})}</td><td>{t.exit_price.toLocaleString("en-US",{maximumFractionDigits:5})}</td><td className={t.net_pnl>=0?"up":"down"}>{t.net_pnl.toFixed(2)}</td><td>{t.r_multiple.toFixed(2)}</td><td>{t.exit_reason}</td></tr>)}
      {!backtestResult.trades.length&&<tr><td colSpan={8}>No se generaron operaciones en este periodo. No se fuerza ninguna señal.</td></tr>}
     </tbody></table></div>
     <p className="signal-note">{backtestResult.notice} El SHORT no descuenta préstamo, funding, margen ni liquidación.</p>
    </div>}
    {!backtestResult&&!backtestError&&<p className="sub">Ejecuta el backtest después de elegir el activo en el panel de señales.</p>}
   </section>

   <section className="panel validation-panel">
    <div className="paneltop"><div><div className="eyebrow">OUT-OF-SAMPLE ROBUSTNESS</div><h2>Walk-Forward & Monte Carlo Lab</h2><p>Reglas congeladas · ventanas cronológicas · bootstrap de operaciones netas</p></div><button onClick={runValidation} disabled={validationLoading}>{validationLoading?"Validando historial…":"Ejecutar validación"}</button></div>
    <div className="validation-controls">
     <label>Periodo total<select value={validationDays} onChange={e=>setValidationDays(e.target.value)}><option value="730">2 años</option><option value="1095">3 años</option></select></label>
     <label>Ventana inicial de referencia<select value={validationInitialDays} onChange={e=>setValidationInitialDays(e.target.value)}><option value="365">365 días</option><option value="540">540 días</option></select></label>
     <label>Ventana fuera de muestra<select value={validationTestDays} onChange={e=>setValidationTestDays(e.target.value)}><option value="30">30 días</option><option value="60">60 días</option><option value="90">90 días</option><option value="180">180 días</option></select></label>
    </div>
    <p className="sub">Activo: {cryptoSymbol}. Capital, riesgo, comisión y slippage utilizan los mismos parámetros del Backtest Lab.</p>
    {validationError&&<div className="notice">{validationError}</div>}
    {validationResult&&<div className="validation-result">
     <div className="validation-summary">
      <article><small>Trades fuera de muestra</small><strong>{validationResult.out_of_sample.metrics.trades}</strong><span>{validationResult.out_of_sample.fold_count} ventanas · {validationResult.out_of_sample.tested_days} días probados</span></article>
      <article><small>Retorno neto OOS</small><strong className={validationResult.out_of_sample.metrics.net_return_pct>=0?"up":"down"}>{validationResult.out_of_sample.metrics.net_return_pct.toFixed(2)}%</strong><span>{validationResult.out_of_sample.metrics.net_pnl.toLocaleString("en-US",{maximumFractionDigits:2})} USDT agregado</span></article>
      <article><small>Profit Factor OOS</small><strong>{validationResult.out_of_sample.metrics.profit_factor==null?"—":validationResult.out_of_sample.metrics.profit_factor.toFixed(2)}</strong><span>Después de costes simulados</span></article>
      <article><small>Drawdown realizado OOS</small><strong className="down">{validationResult.out_of_sample.metrics.max_drawdown_realized_pct.toFixed(2)}%</strong><span>En cierres de operaciones</span></article>
     </div>
     <div className="validation-reference"><b>Ventana inicial de referencia (no optimizada):</b> {validationResult.initial_reference_window.metrics.trades} operaciones · retorno {validationResult.initial_reference_window.metrics.net_return_pct.toFixed(2)}% · PF {validationResult.initial_reference_window.metrics.profit_factor==null?"—":validationResult.initial_reference_window.metrics.profit_factor.toFixed(2)}. No se usó para ajustar reglas.</div>
     <h3>Ventanas fuera de muestra</h3>
     <div className="tablewrap"><table><thead><tr><th>Fold</th><th>Inicio</th><th>Fin</th><th>Días</th><th>Trades</th><th>Win rate</th><th>Retorno neto</th><th>Profit Factor</th><th>Max DD</th></tr></thead><tbody>
      {validationResult.out_of_sample.folds.map(f=><tr key={f.fold}><td>{f.fold}</td><td>{new Date(f.test_start).toLocaleDateString()}</td><td>{new Date(f.test_end).toLocaleDateString()}</td><td>{f.test_days}</td><td>{f.metrics.trades}</td><td>{f.metrics.win_rate_pct.toFixed(1)}%</td><td className={f.metrics.net_return_pct>=0?"up":"down"}>{f.metrics.net_return_pct.toFixed(2)}%</td><td>{f.metrics.profit_factor==null?"—":f.metrics.profit_factor.toFixed(2)}</td><td>{f.metrics.max_drawdown_realized_pct.toFixed(2)}%</td></tr>)}
      {!validationResult.out_of_sample.folds.length&&<tr><td colSpan={9}>No hubo ventanas completas suficientes para evaluar.</td></tr>}
     </tbody></table></div>
     <div className="monte-carlo-box">
      <h3>Monte Carlo · 1,000 simulaciones</h3>
      {validationResult.monte_carlo.status==="OK"&&validationResult.monte_carlo.ending_equity_percentiles&&validationResult.monte_carlo.max_drawdown_percentiles?<>
       <div className="mc-grid">
        <article><small>Capital final P05</small><strong>{validationResult.monte_carlo.ending_equity_percentiles.p05.toLocaleString("en-US",{maximumFractionDigits:0})}</strong></article>
        <article><small>Capital final mediano P50</small><strong>{validationResult.monte_carlo.ending_equity_percentiles.p50.toLocaleString("en-US",{maximumFractionDigits:0})}</strong></article>
        <article><small>Capital final P95</small><strong>{validationResult.monte_carlo.ending_equity_percentiles.p95.toLocaleString("en-US",{maximumFractionDigits:0})}</strong></article>
        <article><small>Prob. bootstrap de pérdida</small><strong>{validationResult.monte_carlo.probability_of_negative_return_pct?.toFixed(1)}%</strong></article>
        <article><small>Max DD P95</small><strong className="down">{validationResult.monte_carlo.max_drawdown_percentiles.p95.toFixed(2)}%</strong></article>
        <article><small>Prob. DD mayor a 20%</small><strong>{validationResult.monte_carlo.probability_max_drawdown_over_20_pct?.toFixed(1)}%</strong></article>
       </div>
      </>:<div className="mc-insufficient"><b>Muestra insuficiente para Monte Carlo.</b> Se observaron {validationResult.monte_carlo.sample_size} operaciones fuera de muestra; se necesitan al menos {validationResult.monte_carlo.minimum_sample_size}. No mostraremos percentiles con una muestra débil.</div>}
     </div>
     <div className="backtest-data"><b>Fuente:</b> {validationResult.provider} · <b>Cobertura:</b> {Object.entries(validationResult.data_coverage_pct).map(([tf,pct])=>tf+" "+pct+"%").join(" · ")} · <b>Reglas:</b> congeladas, sin optimización · <b>Cola no asignada:</b> {validationResult.out_of_sample.unallocated_tail_days} días</div>
     <p className="signal-note">{validationResult.notice} Monte Carlo es un bootstrap de la muestra histórica, no una probabilidad real de mercado. SHORT no contempla préstamo, funding, margen ni liquidación.</p>
    </div>}
    {!validationResult&&!validationError&&<p className="sub">Ejecuta la validación después de seleccionar el activo. Para una muestra útil, comienza con 3 años.</p>}
   </section>
   <div className="twocol">
    <section className="panel"><h2>Paper Trading</h2><p>Orden simulada al último precio validado por el backend.</p>
     <div className="filters"><label>Capital simulado adicional<input type="number" min="0.01" step="any" value={fundAmount} onChange={e=>setFundAmount(e.target.value)}/></label><label>Moneda de la cartera<select value={fundCurrency} onChange={e=>setFundCurrency(e.target.value)}><option value="MXN">MXN</option><option value="USD">USD</option><option value="USDT">USDT</option></select></label></div>
     <button onClick={addCapital} disabled={!paperEnabled}>Agregar capital a la cartera</button>
     <p className="sub">Cada moneda mantiene su propio saldo. No se convierten MXN, USD y USDT automáticamente.</p>
     <label>Símbolo<input value={symbol} onChange={e=>setSymbol(e.target.value.toUpperCase())}/></label>
     <div className="filters"><label>Operación<select value={side} onChange={e=>setSide(e.target.value)}><option>BUY</option><option>SELL</option></select></label><label>Cantidad<input type="number" min="0.000001" step="any" value={qty} onChange={e=>setQty(e.target.value)}/></label></div>
     <button onClick={order} disabled={!paperEnabled}>Enviar orden simulada</button>
     {!paperEnabled&&<p className="sub">Escritura deshabilitada en la demo pública hasta conectar autenticación y portafolios individuales.</p>}
    </section>
    <section className="panel"><h2>Posiciones simuladas</h2>{account?.positions?.length?account.positions.map((p:any)=><div className="position" key={p.symbol}><b>{p.symbol}</b><span>{p.quantity} unidades</span><span>Costo medio {p.average_cost.toFixed(2)} {p.currency}</span></div>):<p>Sin posiciones abiertas.</p>}
     <p className="sub">Carteras: {account?.cash_balances?.length?account.cash_balances.map((wallet:any)=>`${Number(wallet.available_cash).toLocaleString("es-MX",{maximumFractionDigits:2})} ${wallet.currency}`).join(" · "):"Sin saldos cargados"}</p>
     <p className="sub">Órdenes registradas: {account?.orders?.length??0}</p>
    </section>
   </div>
   <footer>
    TORO BRAVO · Research, Risk & Simulated Execution · No constituye asesoría financiera.
    <span style={{display:"block",marginTop:6,fontSize:11,opacity:.65}}>Frontend {FRONTEND_BUILD_COMMIT} · Build {FRONTEND_BUILD_DATE} · API {(apiBuild?.commit||"unknown").slice(0,7)} · Build {apiBuild?.built_at||"unknown"}</span>
    {FRONTEND_BUILD_COMMIT!=="unknown"&&apiBuild?.commit&&apiBuild.commit!=="unknown"&&FRONTEND_BUILD_COMMIT!==apiBuild.commit&&<span role="status" style={{display:"block",marginTop:4,fontSize:11,opacity:.8}}>Aviso: frontend y API corresponden a commits distintos.</span>}
   </footer>
  </section>
 </main>
}
