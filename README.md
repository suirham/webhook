pour ouvrir les ports si pas fait auto :
netsh interface portproxy add v4tov4 listenaddress=0.0.0.0 listenport=8888 connectaddress=127.0.0.1 connectport=8888


et pour suppr la règle en question :
netsh interface portproxy delete v4tov4 listenaddress=0.0.0.0 listenport=8888
