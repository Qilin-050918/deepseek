let active: { utterance: SpeechSynthesisUtterance; done?: (failed:boolean) => void } | undefined
export function stopSpeech() {
  if (!active) return
  const current = active
  active = undefined
  window.speechSynthesis.cancel()
  current.done?.(false)
}
export function speakLocal(text: string, done?: (failed: boolean) => void): boolean {
  try {
    const synth = window.speechSynthesis
    const voice = synth?.getVoices().find(v => v.localService && /^zh(?:[-_]|$)/i.test(v.lang))
    if (!voice || !text) return false
    stopSpeech()
    const utterance = new SpeechSynthesisUtterance(text)
    utterance.voice = voice
    utterance.lang = voice.lang
    const finish = (failed: boolean) => {
      if (active?.utterance !== utterance) return
      active = undefined
      done?.(failed)
    }
    utterance.onend = () => finish(false)
    utterance.onerror = () => finish(true)
    active = { utterance, done }
    synth.speak(utterance)
    return true
  } catch { active = undefined; return false }
}
