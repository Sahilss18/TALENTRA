//rect custom hook file
import { useCallback, useState} from 'react';
import { Alert } from 'react-native';
import { API_URL } from '../constants/api';
 // Replace with your actual API URL

export const useTransactions = (userId)=>{
    const[transactions, setTransactions] = useState([]);
    const [summary,setSummary] = useState({
        income: 0,
        expense: 0,
        balance: 0
    });

    const[isLoading, setIsLoading] = useState(true);
//use callback to memoize the fetch function
    const fetchTransactions = useCallback(async () => {
        try{
            const response = await fetch(`${API_URL}/transactions/${userId}`);
            const data = await response.json();
            setTransactions(data);
        }catch (error) {
            console.error('Error fetching transactions:', error);
        }
    }, [userId]);


        const fetchSummary = useCallback(async () => {
        try{
            const response = await fetch(`${API_URL}/transactions/summary/${userId}`);
            const data = await response.json();
            setSummary(data);
        }catch (error) {
            console.error('Error fetching Summary:', error);
        }
    }, [userId]);

    const loadData = useCallback(async () => {
        if (!userId) return;
        setIsLoading(true);
        try{
            //These function can be run in parallel
            await Promise.all([fetchTransactions(), fetchSummary()]);
        }catch (error) {
            console.error('Error loading data:', error);
        }finally {
            setIsLoading(false);
        }
    }, [userId, fetchTransactions, fetchSummary]);

    const deleteTransaction = async(id)=>{
        try{
            const response= await fetch(`${API_URL}/transactions/${id}`, {method: 'DELETE'});
            if (!response.ok) {
                throw new Error('Failed to delete transaction');
            }
            loadData(); // Refresh the data after deletion
            Alert.alert("Success", "Transaction deleted successfully");
        }catch (error) {
            console.error('Error deleting transaction:', error);
            Alert.alert("Error", error.message );
        }
    }

    return {
        transactions,
        summary,
        isLoading,
        loadData,
        deleteTransaction
    };
}