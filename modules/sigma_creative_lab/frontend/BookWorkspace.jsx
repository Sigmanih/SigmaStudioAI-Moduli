import React from 'react';
import { BookOpen } from 'lucide-react';
import { useApp } from '../../contexts/AppContext';
import TabHeader from '../../components/common/TabHeader';
import BookStudio from './Books/BookStudio';
import '../../styles/03-modules/creative-workspace.css';

export default function BookWorkspace() {
  const { theme } = useApp();
  return <div className="creative-studio cs-workspace" data-theme={theme} data-agent-component="BookWorkspace">
    <TabHeader icon={BookOpen} title="Libri" description="Scrittura, lettura e revisione del manoscritto" />
    <BookStudio />
  </div>;
}
