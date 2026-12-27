import { useState, useEffect, useRef } from 'react';

// Basic script parser for the playground
function parsePlaygroundScript(text: string) {
  const lines = text.split('\n').map(l => l.trim()).filter(Boolean);
  const parsed = [];
  
  for (const line of lines) {
    if (line.startsWith('#')) continue;
    const colonIdx = line.indexOf(':');
    if (colonIdx === -1) continue;
    
    const character = line.substring(0, colonIdx).trim();
    let content = line.substring(colonIdx + 1).trim();
    
    // Extract tags
    const hasTyping = content.includes('[TYPING');
    const hasEdit = content.includes('[EDIT:');
    const hasDelete = content.includes('[DELETE]');
    const hasZoom = content.includes('[ZOOM:');
    
    let editContent = '';
    if (hasEdit) {
      const match = content.match(/\[EDIT:\s*([^\]]+)\]/);
      if (match) editContent = match[1];
    }
    
    // Clean content
    content = content.replace(/\[.*?\]/g, '').trim();
    
    parsed.push({
      character,
      content,
      hasTyping,
      hasEdit,
      editContent,
      hasDelete,
      hasZoom,
      id: Math.random().toString()
    });
  }
  return parsed;
}

function App() {
  const [script, setScript] = useState(
`Beluga: hello
Hecker: hi
Hecker: I know what you did [TYPING: Hecker] [ZOOM: Hecker]
Beluga: wait no [EDIT: yes I did]
Beluga: please [DELETE]`
  );
  
  const [activeMessages, setActiveMessages] = useState<any[]>([]);
  const [isTyping, setIsTyping] = useState<string | null>(null);
  const [zoomActive, setZoomActive] = useState(false);
  const [isPlaying, setIsPlaying] = useState(false);
  const [isRendering, setIsRendering] = useState(false);
  const [renderStatus, setRenderStatus] = useState<string | null>(null);
  
  const playQueue = useRef<any[]>([]);
  
  const handleRenderMP4 = async () => {
    if (isRendering) return;
    setIsRendering(true);
    setRenderStatus('Rendering MP4 video in background...');
    try {
      const res = await fetch('http://localhost:8000/api/render', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ script, fast: true })
      });
      const data = await res.json();
      if (res.ok) {
        setRenderStatus('✅ MP4 Video rendered successfully to data/output/videos!');
      } else {
        setRenderStatus(`❌ Render failed: ${data.error || 'Unknown error'}`);
      }
    } catch (e: any) {
      setRenderStatus('❌ Server offline. Run "python server.py" first.');
    } finally {
      setIsRendering(false);
    }
  };
  
  const processNext = () => {
    if (playQueue.current.length === 0) {
      setIsPlaying(false);
      return;
    }
    
    const msg = playQueue.current.shift();
    
    let delay = 0;
    
    if (msg.hasTyping) {
      setIsTyping(msg.character);
      delay += 1500;
    }
    
    setTimeout(() => {
      setIsTyping(null);
      setActiveMessages(prev => [...prev, msg]);
      
      if (msg.hasZoom) {
        setZoomActive(true);
        setTimeout(() => setZoomActive(false), 800); // 800ms motion blur zoom effect
      }
      
      let nextDelay = 1500;
      
      if (msg.hasEdit) {
        setTimeout(() => {
          setActiveMessages(prev => prev.map(m => m.id === msg.id ? { ...m, content: msg.editContent, isEdited: true } : m));
        }, 1200);
        nextDelay += 1200;
      }
      
      if (msg.hasDelete) {
        setTimeout(() => {
          setActiveMessages(prev => prev.filter(m => m.id !== msg.id));
        }, 1200);
        nextDelay += 1200;
      }
      
      setTimeout(processNext, nextDelay);
      
    }, delay);
  };

  const handlePlay = () => {
    if (isPlaying) return;
    setIsPlaying(true);
    setActiveMessages([]);
    setIsTyping(null);
    setZoomActive(false);
    
    playQueue.current = parsePlaygroundScript(script);
    processNext();
  };

  return (
    <div className="flex h-screen w-full bg-[#313338] text-[#DBDEE1] font-sans">
      {/* Editor Panel */}
      <div className="w-[400px] flex-shrink-0 border-r border-[#1E1F22] bg-[#2B2D31] flex flex-col">
        <div className="p-4 border-b border-[#1E1F22]">
          <h2 className="text-xl font-bold">Playground</h2>
          <p className="text-sm text-[#949BA4]">Test animations before rendering.</p>
        </div>
        <textarea 
          className="flex-1 w-full bg-transparent p-4 resize-none outline-none font-mono text-sm leading-relaxed"
          value={script}
          onChange={(e) => setScript(e.target.value)}
          spellCheck={false}
        />
        <div className="p-4 border-t border-[#1E1F22] space-y-2">
          <button 
            onClick={handlePlay}
            disabled={isPlaying || isRendering}
            className={`w-full py-2.5 rounded text-white font-semibold transition-colors ${isPlaying ? 'bg-[#5865F2]/50 cursor-not-allowed' : 'bg-[#5865F2] hover:bg-[#4752C4]'}`}
          >
            {isPlaying ? 'Playing...' : 'Play Animations'}
          </button>
          <button 
            onClick={handleRenderMP4}
            disabled={isRendering || isPlaying}
            className={`w-full py-2.5 rounded text-white font-semibold transition-colors ${isRendering ? 'bg-[#23A55A]/50 cursor-not-allowed' : 'bg-[#23A55A] hover:bg-[#1F924F]'}`}
          >
            {isRendering ? 'Rendering Video...' : '🎬 Render MP4 Video'}
          </button>
          {renderStatus && (
            <p className="text-xs text-center mt-2 text-[#949BA4] font-mono break-all">{renderStatus}</p>
          )}
        </div>
      </div>
      
      {/* Viewport Panel */}
      <div className="flex-1 relative overflow-hidden bg-[#313338]">
        
        {/* The "Camera" container for Zooms */}
        <div 
          className={`w-full h-full p-8 flex flex-col justify-end transition-all duration-[600ms] ease-out origin-center ${zoomActive ? 'scale-[1.35] blur-[1px]' : 'scale-100 blur-0'}`}
        >
          <div className="max-w-3xl w-full mx-auto space-y-4">
            
            {activeMessages.map((msg) => (
              <div key={msg.id} className="flex gap-4 hover:bg-[#2E3035] p-2 -mx-2 rounded transition-colors animate-in fade-in slide-in-from-bottom-2 duration-300">
                {/* Avatar */}
                <div className="w-10 h-10 rounded-full flex-shrink-0 text-white flex items-center justify-center font-bold text-lg mt-1" 
                     style={{ backgroundColor: `hsl(${msg.character.charCodeAt(0) * 20 % 360}, 65%, 55%)` }}>
                  {msg.character[0].toUpperCase()}
                </div>
                
                {/* Content */}
                <div className="flex-1">
                  <div className="flex items-baseline gap-2">
                    <span className="font-semibold text-white">{msg.character}</span>
                    <span className="text-xs text-[#949BA4]">Today at 9:00 AM</span>
                  </div>
                  <div className="text-[15px] mt-1 break-words">
                    {msg.content}
                    {msg.isEdited && <span className="text-[10px] text-[#949BA4] ml-1">(edited)</span>}
                  </div>
                </div>
              </div>
            ))}
            
            {/* Typing Indicator */}
            {isTyping && (
              <div className="flex gap-2 items-center text-sm font-semibold text-white animate-pulse p-2">
                <span className="w-2 h-2 bg-white rounded-full animate-bounce delay-100"></span>
                <span className="w-2 h-2 bg-white rounded-full animate-bounce delay-200"></span>
                <span className="w-2 h-2 bg-white rounded-full animate-bounce delay-300"></span>
                <span className="ml-2">{isTyping} is typing...</span>
              </div>
            )}
            
          </div>
        </div>
        
      </div>
    </div>
  );
}

export default App;
