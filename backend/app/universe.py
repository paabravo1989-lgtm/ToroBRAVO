from .models import Instrument, AssetClass

UNIVERSE = [
    *[Instrument(symbol=s, name=n, asset_class=AssetClass.US_EQUITY, exchange=e, currency="USD")
      for s,n,e in [
        ("AAPL","Apple Inc.","NASDAQ"),("MSFT","Microsoft Corp.","NASDAQ"),
        ("NVDA","NVIDIA Corp.","NASDAQ"),("AMZN","Amazon.com Inc.","NASDAQ"),
        ("GOOGL","Alphabet Inc.","NASDAQ"),("META","Meta Platforms","NASDAQ"),
        ("JPM","JPMorgan Chase","NYSE"),("BRK-B","Berkshire Hathaway B","NYSE")]],
    *[Instrument(symbol=s, name=n, asset_class=AssetClass.ETF, exchange=e, currency="USD")
      for s,n,e in [
        ("SPY","SPDR S&P 500 ETF","NYSE Arca"),("QQQ","Invesco QQQ Trust","NASDAQ"),
        ("VTI","Vanguard Total Stock Market ETF","NYSE Arca"),("SCHD","Schwab US Dividend Equity ETF","NYSE Arca")]],
    *[Instrument(symbol=s, name=n, asset_class=AssetClass.MX_EQUITY, exchange="BMV", currency="MXN")
      for s,n in [
        ("WALMEX.MX","Walmart de México"),("FEMSAUBD.MX","FEMSA"),
        ("CEMEXCPO.MX","Cemex"),("GFNORTEO.MX","Grupo Financiero Banorte"),
        ("BIMBOA.MX","Grupo Bimbo"),("AMXB.MX","América Móvil")]],
    *[Instrument(symbol=s, name=n, asset_class=AssetClass.CRYPTO, exchange="CRYPTO", currency="USD")
      for s,n in [("BTC-USD","Bitcoin"),("ETH-USD","Ethereum"),("SOL-USD","Solana"),("XRP-USD","XRP")]]
]
