# BTC Short Straddle Intelligence System v2.0

A professional-grade Streamlit dashboard for short straddle trading on Delta Exchange.

## Features
- Real-time market data analysis
- Strike-level writer activity detection
- Dynamic proximity zones
- Decay engine with compression scoring
- Trading journal and performance review

## Deployment
This app is deployed on Streamlit Cloud.

## Configuration
The app creates a `config.json` file on first run with default settings. You can modify these in the CONFIG tab.

## Data Persistence
Note: Streamlit Cloud has ephemeral storage. Your config and journal data will reset when the app restarts. For production use, consider integrating a database.
