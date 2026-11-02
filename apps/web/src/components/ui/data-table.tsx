import type {ReactNode} from 'react';

/** Keep native table markup for screen readers and contain wide records on small screens. */
export function DataTable({children, label = 'Records', className = ''}: {children: ReactNode; label?: string; className?: string}) {
  return <div className={`table-scroll ui-data-table ${className}`} role="region" aria-label={label} tabIndex={0}><table>{children}</table></div>;
}

export function RecordTable({headings, rows, label = 'Records'}: {headings: string[]; rows: ReactNode[][]; label?: string}) {
  return <><DataTable label={label}><thead><tr>{headings.map((heading, index) => <th key={index} scope="col">{heading}</th>)}</tr></thead><tbody>{rows.map((row, index) => <tr key={index}>{row.map((cell, column) => <td key={column}>{cell}</td>)}</tr>)}</tbody></DataTable>{!rows.length && <p className="ui-empty-state">No matching records.</p>}</>;
}
