# Peer to Peer Messaging App

Peer to peer messaging app in python using TCP without any central server.

## Running

Terminal 1: `python main.py --name Sami --listen 5002`
Terminal 2: `python main.py --name Iskandar`

## Commands

`/help`, `/contacts`, `/send <peer> <message>`, `/file <path>`, `/quit`

## Configuration

Configuration and contacts are stored in `config/settings.json`.

## Restrictions

No discovery mechanism, no encryption, no authentication.
