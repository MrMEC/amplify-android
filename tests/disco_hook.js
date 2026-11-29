window.__d = {
  nsSeed: function(){ nsMap()['prince'] = { ts: Date.now(), fv: NS_FV, an: aliasSigFor('prince'), items: [ { id: 'ia-dm', title: 'Dirty Mind', creator: 'Prince', year: '1980', n: 3, cover: '', tr: [['When You Were Mine', 'a.mp3', 200], ['Head', 'b.mp3', 210]] }, { id: 'ia-orch', title: 'Orchestra Plays Prince', creator: 'Prince', year: '1999', n: 1, cover: '', tr: [['Controversy', 'o.mp3', 200]] } ] }; },
  closeNp: function(){ closeNowPlaying(false, false); },
  show: function(){ return [discoShowKey, discoShowMissing]; },
  openArtist: function(k){ openArtistPageNow(k); },
  cb: function(){ var c = document.querySelector('.artist-albums-label .albums-inlib input'); return c ? c.checked : null; },
  open: function(){ openArtistPageNow('prince'); },
  tiles: function(){ return Array.prototype.map.call(document.querySelectorAll('.artist-albums')[0].querySelectorAll('.tile'), function(t){ return [t.querySelector('.tile-name').textContent, (t.querySelector('.tile-sub') || {}).textContent || '', t.classList.contains('tile-missing')]; }); },
  label: function(){ var l = document.querySelector('.artist-albums-label'); return l ? l.textContent : null; },
  openMissing: function(id){ var rec = discoMap()['prince']; var d = rec.albums.filter(function(a){ return a.id === id; })[0]; openDiscoAlbum(d, findArtistEntry('prince')); },
  openOwn: function(name){ var al = buildAlbumIndex().filter(function(a){ return a.album === name; })[0]; openAlbumPage(al.key, 'prince'); },
  rows: function(){ return Array.prototype.map.call(document.querySelectorAll('#stationsGrid .song-row'), function(r){ return [(r.querySelector('.song-row-title') || {}).textContent, (r.querySelector('.song-row-sub') || {}).textContent || '', r.classList.contains('disco-miss')]; }); },
  items: function(id){ var a = streamAlbums['rg:' + id]; return a && a.tracks ? a.tracks.map(function(t){ return t.type + ':' + t.name; }) : null; }
};
