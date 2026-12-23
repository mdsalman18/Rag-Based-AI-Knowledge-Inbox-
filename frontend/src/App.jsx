import AddItemForm from "./components/AddItemForm.jsx";
import AnswerView from "./components/AnswerView.jsx";
import AskForm from "./components/AskForm.jsx";
import ItemList from "./components/ItemList.jsx";
import { useItems } from "./hooks/useItems.js";
import { useQuery } from "./hooks/useQuery.js";

export default function App() {
  const { items, loading: itemsLoading, error: itemsError, refresh, addItem, editItem, removeItem } = useItems();
  const { result, loading: queryLoading, error: queryError, ask } = useQuery();

  const hasReadyItems = items.some((item) => item.status === "ready");

  return (
    <div className="page">
      <header className="header">
        <h1>AI Knowledge Inbox</h1>
        <p className="muted">Save notes or web links, then ask questions with cited sources.</p>
      </header>

      <main className="grid">
        <div className="column">
          <AddItemForm onAdd={addItem} items={items} />
          <ItemList
            items={items}
            loading={itemsLoading}
            error={itemsError}
            onRefresh={refresh}
            onUpdate={editItem}
            onDelete={removeItem}
          />
        </div>

        <div className="column ask-column">
          <AskForm onAsk={ask} loading={queryLoading} hasReadyItems={hasReadyItems} />
          <AnswerView result={result} loading={queryLoading} error={queryError} />
        </div>
      </main>
    </div>
  );
}

