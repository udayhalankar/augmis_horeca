import type {ReactNode} from 'react';

/** All record lists put their own create action here, immediately above the filters/table. */
export function TableHeader({title, actions}: {title: ReactNode; actions?: ReactNode}) {
  return <div className="ui-table-heading"><h2>{title}</h2>{actions && <div className="ui-table-actions">{actions}</div>}</div>;
}
