import React, { useCallback, useEffect, useState } from 'react';
import { Bold, Italic, Underline, Strikethrough, AlignLeft, AlignCenter, AlignRight, AlignJustify, Quote, SeparatorHorizontal } from 'lucide-react';
import { formatSelection } from './bookFormatting';

const ACTIONS = [
  ['bold', 'Grassetto (Ctrl+B)', Bold], ['italic', 'Corsivo (Ctrl+I)', Italic],
  ['underline', 'Sottolineato (Ctrl+U)', Underline], ['strike', 'Barrato', Strikethrough],
  ['left', 'Allinea a sinistra', AlignLeft], ['center', 'Centra', AlignCenter],
  ['right', 'Allinea a destra', AlignRight], ['justify', 'Giustifica', AlignJustify],
  ['quote', 'Citazione', Quote], ['scene', 'Separatore di scena', SeparatorHorizontal],
];

export default function BookTextInput({ value, onChange, onKeyDown, ...props }) {
  const [target, setTarget] = useState(null);
  const [notice, setNotice] = useState('');
  const [selection, setSelection] = useState(null);
  const capture = useCallback(node => setTarget(node), []);
  useEffect(() => {
    if (!selection || !target || target.value !== selection.text) return;
    target.focus({ preventScroll: true });
    target.setSelectionRange(selection.start, selection.end);
    setSelection(null);
  }, [selection, target, value]);
  const apply = command => {
    if (!target || props.disabled) return;
    const result = formatSelection(value, target.selectionStart, target.selectionEnd, command);
    if (result.text.length > (props.maxLength || 200000)) {
      setNotice('La formattazione supererebbe il limite del testo.'); return;
    }
    setNotice('');
    onChange({ target: { value: result.text } });
    setSelection(result);
  };
  return <div className="bk-formatted-input">
    <div className="bk-format-toolbar" role="toolbar" aria-label="Formattazione del testo">
      {ACTIONS.map(([command, label, Icon]) => <button key={command} type="button" title={label} aria-label={label}
        disabled={props.disabled} onMouseDown={event => event.preventDefault()} onClick={() => apply(command)}><Icon size={16} /></button>)}
    </div>
    <textarea {...props} ref={capture} value={value} onChange={onChange} onKeyDown={event => {
      const command = (event.ctrlKey || event.metaKey) && !event.altKey && { b: 'bold', i: 'italic', u: 'underline' }[event.key.toLowerCase()];
      if (command) { event.preventDefault(); apply(command); }
      else onKeyDown?.(event);
    }} />
    {notice && <span role="alert" className="bk-meta">{notice}</span>}
  </div>;
}
